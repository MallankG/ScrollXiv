Title: What Attention Attends to in Hyperbolic PDE Operator Learning with PITT

URL Source: https://arxiv.org/html/2612.39322

Published Time: Thu, 24 Dec 2026 03:43:38 GMT

Markdown Content:
###### Abstract

Transformers such as the Physics-Informed Token Transformer (PITT) are increasingly applied to time-dependent PDEs, yet what their attention actually does, or whether it is even used, is rarely tested. Attention maps offer only correlational evidence: a model can achieve comparable accuracy while ignoring attention.

## 1 Introduction

Attention-based architectures are increasingly used to learn solution operators of time-dependent PDEs[Li et al. (2022)](https://arxiv.org/html/2612.39322#bib.bib4); [Hao et al. (2023)](https://arxiv.org/html/2612.39322#bib.bib5); [Wu et al. (2024)](https://arxiv.org/html/2612.39322#bib.bib6), and a growing line of work equips them with physical priors, including characteristic coordinates, conservation constraints, and time conditioning[Lorsung et al. (2024)](https://arxiv.org/html/2612.39322#bib.bib7); [Braga-Neto (2022)](https://arxiv.org/html/2612.39322#bib.bib12); [Zeng et al. (2025)](https://arxiv.org/html/2612.39322#bib.bib13).

#### Attention tracks characteristic lines causally on inviscid Burgers.

We establish this claim with a suite of interventions. For multi-jump inviscid Burgers, masking the characteristic key set S_{\text{char}} (defined in Section[3.3](https://arxiv.org/html/2612.39322#S3.SS3 "3.3 Diagnostics and tests ‣ 3 Problem Setup and Method ‣ What Attention Attends to in Hyperbolic PDE Operator Learning with PITT")) raises the L_{1} error 57–263\times more than masking a control set S_{\text{ctrl}} that carries the same total attention weight. Consistently, in the unmodified model, attention is concentrated on S_{\text{char}}: \approx 40\% of the top-16 attention keys fall in it, against 5.5\% expected under uniform attention, and the attended offset correlates with the backtracking displacement (Spearman \rho=+0.608\pm 0.091 across three seeds). This is not shock detection: S_{\text{char}} overlaps a shock-position mask S_{\text{phys}} by only 12–15\%.

#### Scope and non-claims.

We study two hyperbolic conservation laws in this work. We do not claim universality across PDE families, nor that attention outperforms convolution in general (on Burgers it matches the matched k9 baseline, and the advection advantage is scenario-specific).

#### Task.

We consider the one-step operator-learning setting for a hyperbolic conservation law: given a short history and a target time offset, the model predicts the solution field at that offset. Concretely, the input is the three frames u(t_{k-2},\cdot), u(t_{k-1},\cdot), u(t_{k},\cdot) together with a gap \tau-t_{k}, and the output is the field u(\tau,\cdot) regressed in one shot, with no autoregression. We use three history frames as a minimal temporal context that lets the model infer local speed and trend while keeping the token feature size small, so this is a design choice rather than a claim of optimality.
