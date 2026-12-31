# Literature check, 2026-12-29

A quick check by web search. Except for [4], only search summaries were read, not the full papers.
Confirm each item in the publication before citing it.

| Survey item | What the search showed |
|---|---|
| [1] Rameshwar et al. (base paper) | Listed with four authors (Rameshwar D. L., Ankush H. V., P. B. Honnavalli, Nagasundari S.); the survey lists two. [DOAJ](https://doaj.org/article/90e52bfb7c1a4126a8622bb21ac9c10b) |
| [15] ModSec-AdvLearn | On [arXiv 2308.04964](https://arxiv.org/abs/2308.04964) (2023, revised 2024). The IEEE TIFS details (volume 20, pages 6693-6705, 2025, DOI 10.1109/TIFS.2025.3583234) match the IEEE citation entry the team supplied; the IEEE page itself was not opened. |
| [4] Belhaj et al. 2026 | **Confirmed** on 2026-12-30 on the [publisher's site](https://irojournals.com/tcsst/article/view/2247): volume 8, issue 3, pages 473-493, DOI 10.36548/jtcsst.2026.3.003. The paper's abstract gives XGBoost a macro F1 of 0.9889 (the figure the survey quotes); its results give 0.9870. |
| [17] Shetty et al. 2026 | A matching title is on the [publisher's site](https://journals.riverpublishers.com/index.php/JMM/article/download/32881/24027?inline=1). |

## Related work the survey does not include
- [Perni et al. (2026), arXiv 2601.11996](https://arxiv.org/abs/2601.11996): classifies MongoDB injection from database logs.
- [Iraqi journal paper (2026)](https://iasj.rdd.edu.iq/journals/uploads/2026/02/14/0a2f20ec1fc137c6f3c2e48f64db7081.pdf): resampling and ensembles for NoSQL injection detection.
- The search also mentioned earlier NoSQL detectors (DNIARS, and a 2019 supervised-learning tool).

The team should read these before claiming that nothing combines MongoDB detection with context.
The search found none that uses endpoint and parameter types, but it was not exhaustive.
