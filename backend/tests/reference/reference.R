# Reference values for tests/test_statistics.py, computed with base R only.
# Regenerate: Rscript tests/reference/reference.R > tests/reference/reference.csv
options(contrasts = c("contr.sum", "contr.poly"))
emit <- function(case, name, value) {
  cat(sprintf("%s,%s,%.15g\n", case, name, as.numeric(value)), sep = "")
}

report <- function(case, data, model, block = NULL) {
  base <- if (is.null(block)) y ~ 1 else y ~ block
  # Keep the written term order; by default R moves squared terms ahead of interactions.
  fit <- lm(terms(model, keep.order = TRUE), data)
  null <- lm(base, data)
  cells <- lm(update(base, . ~ . + cell), data)
  n <- nrow(data)
  emit(case, paste0("coef", seq_along(coef(fit))), coef(fit))
  emit(case, paste0("se", seq_along(coef(fit))), coef(summary(fit))[, 2])
  emit(case, paste0("p", seq_along(coef(fit))), coef(summary(fit))[, 4])
  emit(case, paste0("ci_low", seq_along(coef(fit))), confint(fit)[, 1])
  d <- drop1(fit, . ~ ., test = "F")
  d <- d[setdiff(attr(terms(fit), "term.labels"), "block"), ]
  emit(case, paste0("term_ss", seq_len(nrow(d))), d[["Sum of Sq"]])
  emit(case, paste0("term_df", seq_len(nrow(d))), d[["Df"]])
  emit(case, paste0("term_p", seq_len(nrow(d))), d[["Pr(>F)"]])
  m <- anova(null, fit)
  emit(case, c("model_ss", "model_df", "model_f", "model_p"),
       c(m[2, "Sum of Sq"], m[2, "Df"], m[2, "F"], m[2, "Pr(>F)"]))
  l <- anova(fit, cells)
  emit(case, c("lof_ss", "lof_df", "lof_f", "lof_p", "pe_ss", "pe_df"),
       c(l[2, "Sum of Sq"], l[2, "Df"], l[2, "F"], l[2, "Pr(>F)"], l[2, "RSS"], l[2, "Res.Df"]))
  rss <- deviance(fit); tss <- deviance(null)
  press <- sum((resid(fit) / (1 - hatvalues(fit)))^2)
  emit(case, c("residual_ss", "residual_df", "rmse", "r2", "adj_r2", "pred_r2", "aic", "bic"),
       c(rss, df.residual(fit), sigma(fit), 1 - rss / tss,
         1 - (rss / df.residual(fit)) / (tss / df.residual(null)), 1 - press / tss,
         AIC(fit), BIC(fit)))
  x <- model.matrix(fit)[, -1, drop = FALSE]
  emit(case, paste0("vif", seq_len(ncol(x))), diag(solve(cor(x))))
  emit(case, paste0("cook", seq_len(n)), cooks.distance(fit))
  emit(case, paste0("rstudent", seq_len(n)), rstudent(fit))
  emit(case, paste0("score", seq_len(n)), qqnorm(resid(fit), plot.it = FALSE)$x)
  s <- shapiro.test(resid(fit))
  bp <- n * summary(lm(resid(fit)^2 ~ fitted(fit)))$r.squared
  emit(case, c("shapiro_w", "shapiro_p", "bp", "bp_p"),
       c(s$statistic, s$p.value, bp, pchisq(bp, 1, lower.tail = FALSE)))
}

# ChemReact: CCD in two blocks. Myers, Montgomery & Anderson-Cook (2009), Response Surface
# Methodology, Table 7.6; checked against the data set in the R package rsm 2.10.6.
chem <- data.frame(
  a = c(-1, -1, 1, 1, 0, 0, 0, 0, 0, 0, 1.414, -1.414, 0, 0),
  b = c(-1, 1, -1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 1.414, -1.414),
  block = factor(rep(1:2, each = 7)),
  y = c(80.5, 81.5, 82.0, 83.5, 83.9, 84.3, 84.0, 79.7, 79.8, 79.5, 78.4, 75.6, 78.5, 77.0))
chem$cell <- factor(paste(chem$a, chem$b))
report("chem", chem, y ~ block + a + b + a:b + I(a^2) + I(b^2), "block")

# Made-up unbalanced factorial: three-level categorical by three-level continuous.
mixed <- data.frame(
  g = factor(rep(c("P", "Q", "R"), times = c(6, 5, 6)), levels = c("P", "Q", "R")),
  x = c(-1, -1, 0, 0, 1, 1, -1, 0, 0, 1, 1, -1, -1, 0, 0, 1, 1),
  y = c(41.2, 40.1, 45.3, 46.6, 47.9, 48.8, 38.5, 44.1, 42.7, 49.9, 51.2,
        35.0, 36.4, 39.9, 41.3, 40.2, 38.7))
mixed$cell <- interaction(mixed$g, mixed$x)
report("mixed", mixed, y ~ g + x + g:x + I(x^2))

# Intervals at g = "Q", x = 0.5: mean, one new batch, and the mean of three new batches.
fit <- lm(terms(y ~ g + x + g:x + I(x^2), keep.order = TRUE), mixed)
new <- data.frame(g = factor("Q", levels = levels(mixed$g)), x = 0.5)
emit("intervals", c("fit", "mean_low", "mean_high"), predict(fit, new, interval = "confidence"))
emit("intervals", c("batch_low", "batch_high"),
     predict(fit, new, interval = "prediction")[, 2:3])
emit("intervals", c("three_low", "three_high"),
     predict(fit, new, interval = "prediction", pred.var = sigma(fit)^2 / 3)[, 2:3])

# The same for the average over blocks at a = 0.5, b = -0.5 (block columns set to zero).
fit <- lm(terms(y ~ block + a + b + a:b + I(a^2) + I(b^2), keep.order = TRUE), chem)
x <- c(1, 0, 0.5, -0.5, -0.25, 0.25, 0.25)
half <- qt(0.975, df.residual(fit)) * sqrt(drop(t(x) %*% vcov(fit) %*% x))
emit("block_intervals", c("fit", "mean_low", "mean_high"),
     sum(x * coef(fit)) + c(0, -half, half))

# Mean of three new batches made at slightly different settings (g = "Q").
fit <- lm(terms(y ~ g + x + g:x + I(x^2), keep.order = TRUE), mixed)
new <- data.frame(g = factor("Q", levels = levels(mixed$g)), x = c(0.5, 0.62, 0.35))
x <- colMeans(model.matrix(delete.response(terms(fit)), new, contrasts.arg = fit$contrasts))
center <- mean(predict(fit, new))
half <- qt(0.975, df.residual(fit)) * sqrt(drop(t(x) %*% vcov(fit) %*% x) + sigma(fit)^2 / 3)
emit("varied_batches", c("fit", "low", "high"), center + c(0, -half, half))
