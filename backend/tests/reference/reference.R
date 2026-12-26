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

# Yarn elongation: {3,2} simplex lattice, 15 observations. Cornell (2002), Experiments with
# Mixtures, section 2.8; published fit 11.7, 9.4, 16.4, 19.0, 11.4, -9.6.
mixture <- function(case, data, model, others, block = FALSE) {
  fit <- lm(terms(model, keep.order = TRUE), data)
  null <- if (block) lm(y ~ block, data) else lm(y ~ 1, data)
  n <- nrow(data)
  emit(case, paste0("coef", seq_along(coef(fit))), coef(fit))
  emit(case, paste0("se", seq_along(coef(fit))), coef(summary(fit))[, 2])
  crossed <- grep(":", names(coef(fit)))
  emit(case, paste0("cross_p", seq_along(crossed)), coef(summary(fit))[crossed, 4])
  l <- anova(lm(others, data), fit)
  emit(case, c("linear_ss", "linear_df", "linear_p"), c(l[2, "Sum of Sq"], l[2, "Df"], l[2, "Pr(>F)"]))
  m <- anova(null, fit)
  emit(case, c("model_ss", "model_df", "model_p"), c(m[2, "Sum of Sq"], m[2, "Df"], m[2, "Pr(>F)"]))
  rss <- deviance(fit); tss <- deviance(null)
  press <- sum((resid(fit) / (1 - hatvalues(fit)))^2)
  emit(case, c("residual_ss", "r2", "adj_r2", "pred_r2", "aic", "bic"),
       c(rss, 1 - rss / tss, 1 - (rss / df.residual(fit)) / (tss / df.residual(null)),
         1 - press / tss, AIC(fit), BIC(fit)))
  fit
}
yarn <- data.frame(
  a = c(1, 1, .5, .5, .5, 0, 0, 0, 0, 0, 0, 0, .5, .5, .5),
  b = c(0, 0, .5, .5, .5, 1, 1, .5, .5, .5, 0, 0, 0, 0, 0),
  y = c(11.0, 12.4, 15.0, 14.8, 16.1, 8.8, 10.0, 10.0, 9.7, 11.8, 16.8, 16.0, 17.7, 16.4, 16.6))
yarn$c <- 1 - yarn$a - yarn$b
fit <- mixture("yarn", yarn, y ~ 0 + a + b + c + a:b + a:c + b:c, y ~ a:b + a:c + b:c)
emit("yarn", c("fit", "batch_low", "batch_high"),
     predict(fit, data.frame(a = .2, b = .3, c = .5), interval = "prediction"))

# Made-up special cubic in two blocks: simplex centroid design run twice.
centroid <- data.frame(
  a = c(1, 0, 0, .5, .5, 0, 1/3), b = c(0, 1, 0, .5, 0, .5, 1/3), c = c(0, 0, 1, 0, .5, .5, 1/3))
cubic <- rbind(centroid, centroid)
cubic$block <- factor(rep(1:2, each = 7))
cubic$y <- c(30.1, 42.3, 25.7, 41.0, 33.9, 30.2, 44.5, 31.6, 43.1, 27.9, 41.5, 35.8, 32.6, 45.2)
# The block column comes first in our matrix; sum coding written out to leave out the intercept.
cubic$s <- ifelse(cubic$block == 1, 1, -1)
invisible(mixture("cubic", cubic, y ~ 0 + s + a + b + c + a:b + a:c + b:c + a:b:c,
                  y ~ s + a:b + a:c + b:c + a:b:c, TRUE))

# L9 with three repeats, three factors used: larger-the-better ratios and their ANOVA.
l9 <- data.frame(
  A = factor(rep(1:3, each = 3)), B = factor(rep(1:3, 3)),
  C = factor(c(1, 2, 3, 2, 3, 1, 3, 1, 2)))
repeats <- matrix(c(41.2, 42.0, 40.3, 45.1, 44.2, 46.0, 39.9, 41.5, 40.8, 50.2, 49.1, 51.3,
                    47.7, 48.8, 46.9, 44.4, 43.0, 45.5, 52.6, 53.9, 51.8, 55.0, 54.1, 56.2,
                    49.5, 48.1, 50.4), 9, byrow = TRUE)
l9$sn <- -10 * log10(rowMeans(1 / repeats^2))
emit("l9", paste0("larger", 1:9), l9$sn)
emit("l9", paste0("smaller", 1:9), -10 * log10(rowMeans(repeats^2)))
emit("l9", paste0("nominal", 1:9),
     10 * log10(rowMeans(repeats)^2 / apply(repeats, 1, var)))
fit <- lm(sn ~ A + B + C, l9, contrasts = list(A = "contr.sum", B = "contr.sum", C = "contr.sum"))
t <- anova(fit)
emit("l9", paste0("ss", 1:4), t[["Sum Sq"]])
emit("l9", paste0("p", 1:3), t[["Pr(>F)"]][1:3])
best <- sapply(c("A", "B", "C"), function(f) which.max(tapply(l9$sn, l9[[f]], mean)))
emit("l9", paste0("best", 1:3), best)
emit("l9", "predicted", predict(fit, data.frame(A = factor(best[1], levels = 1:3),
  B = factor(best[2], levels = 1:3), C = factor(best[3], levels = 1:3))))

# Canonical analysis of ChemReact, block columns averaged out.
fit <- lm(y ~ block + a + b + a:b + I(a^2) + I(b^2), chem)
cf <- coef(fit)
B <- matrix(c(cf["I(a^2)"], cf["a:b"] / 2, cf["a:b"] / 2, cf["I(b^2)"]), 2)
xs <- solve(-2 * B, cf[c("a", "b")])
emit("canonical", c("a", "b", "predicted"), c(xs, cf[1] + sum(xs * cf[c("a", "b")]) / 2))
emit("canonical", c("eigen1", "eigen2"), sort(eigen(B)$values))

# Made-up cubic in one factor, with a two-level categorical factor and their interaction.
cubic1 <- data.frame(
  a = c(-1, -1, -.5, -.5, 0, 0, .5, .5, 1, 1, 0, -1), b = c(-1, 1, -1, 1, -1, 1, -1, 1, -1, 1, -1, 1),
  y = c(12.1, 15.3, 18.9, 20.2, 19.8, 22.5, 18.1, 21.7, 21.9, 26.8, 20.4, 14.6))
cubic1$cell <- factor(paste(cubic1$a, cubic1$b))
cubic1$b <- factor(cubic1$b)
report("polynomial", cubic1, y ~ a + b + a:b + I(a^2) + I(a^3))

# Made-up mixture with process factors: a continuous z and a categorical g with three levels.
mixes <- rbind(diag(3), c(.5, .5, 0), c(.5, 0, .5), c(0, .5, .5), rep(1/3, 3))
i <- rep(1:7, 6)
z <- rep(c(-1, 0, 1, 1, -1, 0), each = 7)
g <- (seq_along(i) + (seq_along(i) - 1) %/% 7) %% 3 + 1
combined <- data.frame(a = mixes[i, 1], b = mixes[i, 2], c = mixes[i, 3], z = z,
  g1 = c(1, 0, -1)[g], g2 = c(0, 1, -1)[g])
combined$y <- with(combined, 40 * a + 30 * b + 22 * c + 25 * a * b - 3 * z * a - 6 * z * c -
  2 * z^2 + 2 * g1 - g2 + 1.5 * z * g1) + sin(1:42 * 2.3) * 1.2
blend <- "a + b + c + a:b + a:c + b:c"
xz <- "a:z + b:z + c:z"; xg <- "a:g1 + a:g2 + b:g1 + b:g2 + c:g1 + c:g2"
zg <- "z:g1 + z:g2"; zz <- "I(z^2)"
model <- function(...) lm(terms(as.formula(paste("y ~ 0 +", paste(c(...), collapse = " + "))),
                               keep.order = TRUE), combined)
full <- model(blend, xz, xg, zg, zz)
emit("combined", paste0("coef", seq_along(coef(full))), coef(full))
emit("combined", paste0("se", seq_along(coef(full))), coef(summary(full))[, 2])
parts <- list(linear = model("1", "a:b + a:c + b:c", xz, xg, zg, zz) , z = model(blend, xg, zg, zz),
              mix_z = model(blend, "z", xg, zg, zz), g = model(blend, xz, zg, zz),
              mix_g = model(blend, xz, "g1 + g2", zg, zz), zg = model(blend, xz, xg, zz),
              zz = model(blend, xz, xg, zg))
for (name in names(parts)) {
  t <- anova(parts[[name]], full)
  emit("combined", paste0(name, c("_ss", "_df", "_p")), c(t[2, "Sum of Sq"], t[2, "Df"], t[2, "Pr(>F)"]))
}
t <- anova(lm(y ~ 1, combined), full)
emit("combined", c("model_ss", "model_df", "model_p"), c(t[2, "Sum of Sq"], t[2, "Df"], t[2, "Pr(>F)"]))
new <- data.frame(a = .2, b = .3, c = .5, z = .4, g1 = 0, g2 = 1)
emit("combined", c("fit", "batch_low", "batch_high"), predict(full, new, interval = "prediction"))
plain <- model(blend, "z", "g1 + g2", zz)
emit("combined_plain", paste0("coef", seq_along(coef(plain))), coef(plain))
