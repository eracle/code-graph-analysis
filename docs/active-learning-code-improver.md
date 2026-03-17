# Active Learning Code Improver

Use Bayesian active learning (GPR + BALD) to efficiently triage which code symbols an LLM agent should review, instead of blindly sending every function to the LLM.

## Concept

The system maintains a Gaussian Process model that learns which code patterns correlate with "needs improvement". An AI agent (Claude Code) acts as the labeling oracle — it reads code, decides whether it needs improvement, and feeds labels back. The GP learns from these decisions to prioritize which symbols to ask about next.

```
Agent (Claude Code)                  CLI/MCP tool
    │                                     │
    ├─── improve init <path> ───────────► Build graph, extract features, init GP
    │                                     │
    ├─── improve next ◄─────────────────► GP picks best candidate, returns symbol info
    │                                     │
    │  (reads code, reasons about it)     │
    │                                     │
    ├─── improve label <id> <0|1> ──────► Update GP, persist state
    │         "reason text"               │
    │                                     │
    │  ... repeat ...                     │
    │                                     │
    ├─── improve status ◄───────────────► Progress, balance, reviewed count
    ├─── improve report ◄───────────────► Ranked findings
```

The GP is a **ranker/selector**, the agent is the **decision maker**. The GP never auto-labels — it only picks what to ask about next.

## Literature Findings

### What predicts code quality (ranked by impact)

**1. Process metrics dominate (AUC >0.90)**

Git-derived signals are the single strongest predictor family for defect-prone code. They dramatically outperform all product metrics — recalls of 98% vs 44%, AUCs of 95% vs 54% in head-to-head comparisons.

Key metrics: commit count, distinct authors, file age, churn (lines added+deleted), change frequency.

Sources:
- Nagappan et al. — "Use of Relative Code Churn Measures to Predict System Defect Density" (ICSE 2005)
- Rahman et al. — "How and Why Process Metrics Are Better" (ICSE 2013)
- Kondo et al. — "Revisiting Process vs Product Metrics" (EMSE 2021)

**2. Graph structural features are independently predictive**

A node's position in the call graph predicts defect-proneness independent of code metrics. node2vec embeddings on call graphs capture "architectural role" information that flat metrics miss.

Key metrics: PageRank, betweenness centrality, clustering coefficient, node2vec embeddings.

Sources:
- Phan & Jannesari — "node2defect: Using Network Embedding Defect Prediction" (ASE 2018)
- struc2vec (KDD 2017) — structural role embeddings
- Call graph embedding comparisons (Cluster Computing, 2025) — node2vec generally outperforms DeepWalk

**3. Classic complexity metrics are a solid baseline**

OO metrics (CBO, WMC, RFC, LCOM, DIT) consistently rank high in feature importance. Cyclomatic complexity + LOC + parameter count cover ~80% of the value of the full CK suite. Halstead metrics are redundant with cyclomatic complexity.

Sources:
- Rebro (2023) — "Source Code Metrics for Software Defects Prediction" (arXiv:2301.08022)
- Enhanced SDP Framework (PeerJ CS, 2023) — CBO and WMC as top features

**4. Neural code embeddings add modest gains (+5-15%)**

CodeBERT, code2vec, GraphCodeBERT require GPU infrastructure. Hybrid approaches (metrics + embeddings) win, but marginal gain over metrics alone is small for defect prediction. Not worth the infrastructure cost at this stage.

Sources:
- Guo et al. — GraphCodeBERT (ICLR 2021)
- Alon et al. — code2vec (POPL 2019)

### Active learning for code quality

Active learning achieves full-data performance with significantly smaller training sets for defect prediction: 13% F-measure improvement, 11% AUC improvement over random sampling. The balance-driven explore/exploit strategy maps directly to the class imbalance problem (most code is "fine").

Sources:
- Lu et al. — "Defect Prediction with Active Learning and Dimensionality Reduction" (IEEE 2014)
- "Data-efficient Software Defect Prediction via Active Learning" (Information Sciences, 2024)

## Feature Vector Design

### Tier 1 — Call graph metrics (free, already available)

Extracted directly from the existing code-graph-analysis call graph. No additional parsing needed.

```
fan_in                    # in-degree (number of callers)
fan_out                   # out-degree (number of callees)
fan_ratio                 # fan_in / (fan_out + 1)
is_leaf                   # fan_out == 0
is_root                   # fan_in == 0
loc                       # end_line - start_line
symbol_kind               # one-hot encoded (function, method, class, etc.)
pagerank                  # PageRank centrality
betweenness               # betweenness centrality
clustering_coeff          # local clustering coefficient
```

Dimensions: ~15-20 (depending on number of symbol kinds)

### Tier 2 — Lightweight source metrics

Cheap to compute from source code with regex or lightweight AST traversal.

```
cyclomatic_complexity     # count of branches (if/elif/for/while/and/or/except)
parameter_count           # number of function parameters
nesting_depth             # maximum indentation level or AST depth
return_count              # number of return statements
has_try_catch             # boolean
local_variable_count      # assignments in function scope
```

Dimensions: +6

### Tier 3 — Git process metrics (highest signal)

Derived from git history. The literature is emphatic: these are the single strongest predictor family.

```
commit_count              # total commits touching this symbol's file
distinct_authors          # number of unique committers
file_age_days             # days since file creation
churn                     # lines added + deleted over last N days
change_frequency          # commits per time period
```

Dimensions: +5

### Tier 4 — node2vec graph embeddings

Random walks on the call graph, then word2vec to produce fixed-length embeddings. Captures structural roles that flat metrics miss ("bottleneck hub" vs "deep chain leaf").

```
node2vec embedding        # 64-128 dimensions
```

Parameters: walk length 40-80, walks per node 10-20, p/q tunable (BFS vs DFS bias).

## GP Model Details

### Surrogate: Gaussian Process Regression

- Kernel: `ConstantKernel(1.0) * RBF(length_scale=sqrt(input_dim))`
- Regularization: `alpha=0.1` (Tikhonov)
- Why GPR over GPC: exact closed-form posterior with calibrated uncertainty. GPC with Laplace approximation produces degenerate ~0.5 predictions on weakly separable data.

### Acquisition: BALD (Bayesian Active Learning by Disagreement)

```
BALD = H(E[p]) - E[H(p)]
```

High BALD = the model "disagrees with itself" the most = most informative to label.

### Strategy: Balance-driven explore/exploit

```
if negatives > positives:
    EXPLOIT — prioritize finding positives (likely problematic code)
else:
    EXPLORE — use BALD for maximum information gain
```

### Training set balancing

Subsample majority class to max 2x minority class before each GP fit. GP predictions become near-constant when one class overwhelms the other.

### Probability via probit link

```
P(needs_improvement) = P(f > 0.5) = 1 - Phi(0.5, loc=mean, scale=std)
```

## Implementation Roadmap

### Phase 1 — Core pipeline with Tier 1 features

- `BayesianQualifier` class (GPR + BALD + balance-driven strategy)
- Feature extractor: graph metrics only (fan-in, fan-out, PageRank, etc.)
- CLI commands: `improve init`, `improve next`, `improve label`, `improve status`, `improve report`
- State persistence to `.code-graph/improver.pickle`
- MCP tools mirroring CLI commands

### Phase 2 — Tier 2+3 features

- Add lightweight source metrics (cyclomatic complexity, nesting depth, etc.)
- Add git process metrics (churn, authors, age)
- Feature vector becomes ~25-30 dimensions

### Phase 3 — Graph embeddings (Tier 4)

- node2vec integration (pecanpy or custom random walks)
- Concatenate with metric features
- Feature vector becomes ~90-160 dimensions

### Phase 4 — Refinements

- Warm-start from previous sessions (persist labels across runs)
- Configurable "what does improve mean" (code smells, bugs, performance, security)
- Batch mode (suggest top-N candidates instead of one at a time)
- Export findings to GitHub issues or PR comments
