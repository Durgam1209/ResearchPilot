import { useEffect, useRef, useState } from "react";
import * as pdfjsLib from "pdfjs-dist";
import type { PDFDocumentProxy, RenderTask } from "pdfjs-dist";
import { AlertCircle, Download, Loader2 } from "lucide-react";
import { Button } from "../ui/Button";

pdfjsLib.GlobalWorkerOptions.workerSrc = new URL(
  "pdfjs-dist/build/pdf.worker.min.mjs",
  import.meta.url
).toString();

export interface PdfOutlineNode {
  title: string;
  pageNumber: number | null;
  items: PdfOutlineNode[];
}

async function resolveOutline(
  pdfDoc: PDFDocumentProxy,
  rawItems: Awaited<ReturnType<PDFDocumentProxy["getOutline"]>>
): Promise<PdfOutlineNode[]> {
  if (!rawItems || rawItems.length === 0) {
    return [];
  }
  const nodes: PdfOutlineNode[] = [];
  for (const item of rawItems) {
    let pageNumber: number | null = null;
    try {
      let dest = item.dest;
      if (typeof dest === "string") {
        dest = await pdfDoc.getDestination(dest);
      }
      if (Array.isArray(dest) && dest[0]) {
        const ref = dest[0] as Parameters<PDFDocumentProxy["getPageIndex"]>[0];
        const idx = await pdfDoc.getPageIndex(ref);
        pageNumber = idx + 1;
      }
    } catch {
      pageNumber = null;
    }
    const children = item.items?.length ? await resolveOutline(pdfDoc, item.items) : [];
    nodes.push({
      title: item.title || "Untitled section",
      pageNumber,
      items: children,
    });
  }
  return nodes;
}

export function PdfThumbnail({
  pdfDoc,
  pageNumber,
  active,
  onSelect,
}: {
  pdfDoc: PDFDocumentProxy;
  pageNumber: number;
  active: boolean;
  onSelect: () => void;
}) {
  const containerRef = useRef<HTMLButtonElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const renderedRef = useRef(false);

  useEffect(() => {
    renderedRef.current = false;
  }, [pdfDoc, pageNumber]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    let cancelled = false;
    let renderTask: RenderTask | null = null;

    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries.some((entry) => entry.isIntersecting);
        if (!visible || renderedRef.current || cancelled) return;
        renderedRef.current = true;

        void pdfDoc.getPage(pageNumber).then((page) => {
          if (cancelled || !canvasRef.current) return;
          const viewport = page.getViewport({ scale: 0.22 });
          const canvas = canvasRef.current;
          const ctx = canvas.getContext("2d");
          if (!ctx) return;
          canvas.width = Math.max(1, Math.floor(viewport.width));
          canvas.height = Math.max(1, Math.floor(viewport.height));
          renderTask = page.render({ canvasContext: ctx, viewport, canvas });
          void renderTask.promise.catch(() => undefined);
        });
      },
      { threshold: 0.1 }
    );

    observer.observe(el);
    return () => {
      cancelled = true;
      observer.disconnect();
      renderTask?.cancel();
    };
  }, [pdfDoc, pageNumber]);

  return (
    <button
      ref={containerRef}
      type="button"
      onClick={onSelect}
      className={`rp-thumb-btn ${active ? "active" : ""}`}
      aria-label={`Go to page ${pageNumber}`}
      aria-current={active ? "page" : undefined}
    >
      <canvas ref={canvasRef} className="rp-thumb-canvas" />
      <span className="rp-thumb-label">Page {pageNumber}</span>
    </button>
  );
}

export function usePdfDocument(fileUrl: string) {
  const [pdfDoc, setPdfDoc] = useState<PDFDocumentProxy | null>(null);
  const [numPages, setNumPages] = useState<number>(0);
  const [outline, setOutline] = useState<PdfOutlineNode[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    let loadedDoc: PDFDocumentProxy | null = null;
    setLoading(true);
    setError(null);
    setPdfDoc(null);
    setOutline([]);

    const loadingTask = pdfjsLib.getDocument({ url: fileUrl });
    loadingTask.promise
      .then(async (doc) => {
        if (!active) {
          await doc.destroy();
          return;
        }
        loadedDoc = doc;
        setPdfDoc(doc);
        setNumPages(doc.numPages);
        try {
          const rawOutline = await doc.getOutline();
          const resolved = await resolveOutline(doc, rawOutline);
          if (active) setOutline(resolved);
        } catch {
          if (active) setOutline([]);
        }
        if (active) setLoading(false);
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Failed to render PDF document.");
        setLoading(false);
      });

    return () => {
      active = false;
      void loadingTask.destroy();
      if (loadedDoc) {
        void loadedDoc.destroy();
      }
    };
  }, [fileUrl]);

  return { pdfDoc, numPages, outline, loading, error };
}

export function PdfPageViewport({
  pdfDoc,
  pageNumber,
  zoom,
  loading,
  error,
  downloadUrl,
}: {
  pdfDoc: PDFDocumentProxy | null;
  pageNumber: number;
  zoom: number;
  loading: boolean;
  error: string | null;
  downloadUrl: string;
}) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [rendering, setRendering] = useState(false);
  const [pageError, setPageError] = useState<string | null>(null);

  useEffect(() => {
    if (!pdfDoc || pageNumber < 1 || pageNumber > pdfDoc.numPages) {
      return;
    }

    let cancelled = false;
    let activeTask: RenderTask | null = null;
    setRendering(true);
    setPageError(null);

    void pdfDoc
      .getPage(pageNumber)
      .then((page) => {
        if (cancelled || !canvasRef.current) return;
        const dpr = Math.min(window.devicePixelRatio || 1, 2);
        const viewport = page.getViewport({ scale: zoom * dpr });
        const cssViewport = page.getViewport({ scale: zoom });
        const canvas = canvasRef.current;
        const ctx = canvas.getContext("2d");
        if (!ctx) return;

        canvas.width = Math.max(1, Math.floor(viewport.width));
        canvas.height = Math.max(1, Math.floor(viewport.height));
        canvas.style.width = `${Math.floor(cssViewport.width)}px`;
        canvas.style.height = `${Math.floor(cssViewport.height)}px`;

        activeTask = page.render({ canvasContext: ctx, viewport, canvas });
        return activeTask.promise;
      })
      .then(() => {
        if (!cancelled) setRendering(false);
      })
      .catch((err) => {
        if (cancelled) return;
        if (err && typeof err === "object" && "name" in err && err.name === "RenderingCancelledException") {
          return;
        }
        setPageError(err instanceof Error ? err.message : "Failed to render page.");
        setRendering(false);
      });

    return () => {
      cancelled = true;
      activeTask?.cancel();
    };
  }, [pdfDoc, pageNumber, zoom]);

  if (loading) {
    return (
      <div className="rp-state-box">
        <div className="rp-state-icon">
          <Loader2 size={18} className="rp-spin" />
        </div>
        <div className="rp-state-desc">Loading original PDF...</div>
      </div>
    );
  }

  if (error || pageError) {
    return (
      <div className="rp-state-box" role="alert">
        <div
          className="rp-state-icon"
          style={{ background: "var(--danger-bg)", color: "var(--danger-text)" }}
        >
          <AlertCircle size={18} />
        </div>
        <div className="rp-state-title">Unable to render PDF in viewer</div>
        <div className="rp-state-desc">{error || pageError}</div>
        <a href={downloadUrl}>
          <Button variant="secondary" size="sm">
            <Download size={14} /> Download original PDF
          </Button>
        </a>
      </div>
    );
  }

  if (pdfDoc && (pageNumber < 1 || pageNumber > pdfDoc.numPages)) {
    return (
      <div className="rp-state-box">
        <div className="rp-state-title">Page out of range</div>
        <div className="rp-state-desc">
          Requested page {pageNumber}, but this document has {pdfDoc.numPages} page(s).
        </div>
      </div>
    );
  }

  return (
    <div className="rp-pdf-stage">
      {rendering && (
        <div className="rp-pdf-rendering-pill">
          <Loader2 size={13} className="rp-spin" /> Rendering page {pageNumber}...
        </div>
      )}
      <canvas ref={canvasRef} className="rp-pdf-canvas" />
    </div>
  );
}
