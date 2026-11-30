import math


def _betacf(a: float, b: float, x: float) -> float:
    """Evaluate continued fraction for incomplete beta function via modified Lentz's method."""
    max_iter = 200
    eps = 3.0e-12
    fpmin = 1.0e-30

    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d

    for m in range(1, max_iter + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c

        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def regularized_incomplete_beta(x: float, a: float, b: float) -> float:
    """Compute regularized incomplete beta function I_x(a, b) for x in [0, 1]."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(
        math.lgamma(a + b)
        - math.lgamma(a)
        - math.lgamma(b)
        + a * math.log(x)
        + b * math.log(1.0 - x)
    )
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def student_t_two_sided_p(t_stat: float, df: float) -> float:
    """Exact two-sided p-value for Student's t-distribution."""
    if df <= 0.0:
        return 1.0
    if not math.isfinite(t_stat):
        return 0.0
    x = df / (df + t_stat * t_stat)
    return max(0.0, min(1.0, regularized_incomplete_beta(x, df / 2.0, 0.5)))


def student_t_critical_95(df: float) -> float:
    """Two-sided 95% Student's t critical value via bisection."""
    if df <= 0.0:
        return 1.96
    lo, hi = 0.0, 100.0
    for _ in range(80):
        mid = (lo + hi) / 2.0
        if student_t_two_sided_p(mid, df) > 0.05:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def _quantile_sorted(sorted_vals: list[float], q: float) -> float:
    n = len(sorted_vals)
    if n == 1:
        return sorted_vals[0]
    pos = q * (n - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def _sample_variance(vals: list[float], mean_val: float) -> float:
    if len(vals) < 2:
        return 0.0
    return sum((v - mean_val) ** 2 for v in vals) / (len(vals) - 1)


def compute_descriptive_stats(values: list[float]) -> dict[str, float | None]:
    """Compute sample descriptive metrics including median, IQR, and 95% Student-t CI."""
    n = len(values)
    sorted_vals = sorted(values)
    mean_val = sum(sorted_vals) / n
    var_val = _sample_variance(sorted_vals, mean_val)
    std_val = math.sqrt(var_val)
    q25 = _quantile_sorted(sorted_vals, 0.25)
    median_val = _quantile_sorted(sorted_vals, 0.50)
    q75 = _quantile_sorted(sorted_vals, 0.75)

    ci_low: float | None = None
    ci_high: float | None = None
    if n >= 2:
        t_crit = student_t_critical_95(float(n - 1))
        margin = t_crit * (std_val / math.sqrt(n))
        ci_low = mean_val - margin
        ci_high = mean_val + margin

    return {
        "n": float(n),
        "mean": round(mean_val, 6),
        "std": round(std_val, 6),
        "min": round(sorted_vals[0], 6),
        "q25": round(q25, 6),
        "median": round(median_val, 6),
        "q75": round(q75, 6),
        "iqr": round(q75 - q25, 6),
        "max": round(sorted_vals[-1], 6),
        "ci95_low": round(ci_low, 6) if ci_low is not None else None,
        "ci95_high": round(ci_high, 6) if ci_high is not None else None,
    }


def compute_welch_t_test(
    group_a: list[float], group_b: list[float]
) -> tuple[dict[str, float | None], list[str]]:
    """Perform two-sided Welch's t-test with Welch-Satterthwaite df and Cohen's d."""
    warnings: list[str] = []
    n_a, n_b = len(group_a), len(group_b)
    mean_a = sum(group_a) / n_a
    mean_b = sum(group_b) / n_b
    var_a = _sample_variance(group_a, mean_a)
    var_b = _sample_variance(group_b, mean_b)

    if n_a < 3 or n_b < 3:
        warnings.append(
            "Small sample size (n < 3 in at least one group); interpret p-value cautiously."
        )

    se_sq = (var_a / n_a) + (var_b / n_b)
    if se_sq == 0.0:
        warnings.append("Zero sample variance in both groups; t-statistic is undefined.")
        return (
            {
                "mean_a": round(mean_a, 6),
                "std_a": round(math.sqrt(var_a), 6),
                "mean_b": round(mean_b, 6),
                "std_b": round(math.sqrt(var_b), 6),
                "mean_diff": round(mean_a - mean_b, 6),
                "t_statistic": None,
                "degrees_of_freedom": None,
                "p_value": None,
                "cohens_d": None,
            },
            warnings,
        )

    t_stat = (mean_a - mean_b) / math.sqrt(se_sq)
    num = se_sq ** 2
    den = ((var_a / n_a) ** 2) / (n_a - 1) + ((var_b / n_b) ** 2) / (n_b - 1)
    df = num / den if den > 0 else float(n_a + n_b - 2)
    p_val = student_t_two_sided_p(t_stat, df)

    pooled_var = (((n_a - 1) * var_a) + ((n_b - 1) * var_b)) / (n_a + n_b - 2)
    cohens_d = (mean_a - mean_b) / math.sqrt(pooled_var) if pooled_var > 0 else None

    return (
        {
            "mean_a": round(mean_a, 6),
            "std_a": round(math.sqrt(var_a), 6),
            "mean_b": round(mean_b, 6),
            "std_b": round(math.sqrt(var_b), 6),
            "mean_diff": round(mean_a - mean_b, 6),
            "t_statistic": round(t_stat, 6),
            "degrees_of_freedom": round(df, 4),
            "p_value": round(p_val, 6),
            "cohens_d": round(cohens_d, 6) if cohens_d is not None else None,
        },
        warnings,
    )


def compute_pearson_correlation(
    xs: list[float], ys: list[float]
) -> tuple[dict[str, float | None], list[str]]:
    """Compute Pearson correlation coefficient r, R^2, and two-sided Student's t p-value."""
    warnings: list[str] = []
    n = len(xs)
    if n < 5:
        warnings.append("Fewer than 5 paired points; correlation estimates may be unstable.")

    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    dx = [x - mean_x for x in xs]
    dy = [y - mean_y for y in ys]
    sxx = sum(v * v for v in dx)
    syy = sum(v * v for v in dy)
    sxy = sum(a * b for a, b in zip(dx, dy, strict=True))

    if sxx == 0.0 or syy == 0.0:
        warnings.append("Zero variance in at least one metric; Pearson r is undefined.")
        return (
            {"r": None, "r_squared": None, "t_statistic": None, "degrees_of_freedom": float(n - 2), "p_value": None},
            warnings,
        )

    r = max(-1.0, min(1.0, sxy / math.sqrt(sxx * syy)))
    r_sq = r * r
    df = float(n - 2)
    if abs(r) >= 1.0:
        t_stat = math.copysign(math.inf, r)
        p_val = 0.0
    else:
        t_stat = r * math.sqrt(df / (1.0 - r_sq))
        p_val = student_t_two_sided_p(t_stat, df)

    return (
        {
            "r": round(r, 6),
            "r_squared": round(r_sq, 6),
            "t_statistic": round(t_stat, 6) if math.isfinite(t_stat) else None,
            "degrees_of_freedom": df,
            "p_value": round(p_val, 6),
        },
        warnings,
    )
