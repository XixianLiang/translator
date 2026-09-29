# 英俄互译试验与下一款模型（2026-09-29）

TranslateGemma 12B 已下载，并在补齐相同术语提示、固定短语与 QA 后完成 68 句本机对照；结果见 [TranslateGemma 12B 评测](STAGE_4_TRANSLATEGEMMA_EVAL.md)。当前暂留 Hy-MT2 7B 默认模型，待重点语义错误复核。下文保留下载前的选型依据与操作记录。

## 现有 Hy-MT2 7B 的实测

沿用较长生活句的 22 个情景：英文→俄文 12 句、俄文→英文 10 句。中英输入是同一场景的独立措辞，不是严格等价的人工审定平行语料，不能拿两组输出直接算准确率。全部是本机文字输入、模型直接翻译。测试集见 [英文及俄文原句](evals/travel_dialogue_enru_20260929.jsonl)，完整结果见 [7B 英俄输出](evals/travel_dialogue_enru_7b_20260929.jsonl)。单句墙钟时间中位数 2.42 秒，不含听写与 HTTP。

先前俄→中出现的两个问题，在俄→英的第一跳有所改善：

| 编号 | 俄语原意 | 俄→中直接输出 | 俄→英输出 |
| --- | --- | --- | --- |
| B07 | 行李**超重**，补 2000 卢布 | “**优先登机**，额外支付 2000 卢布” | “pay an extra two thousand rubles for **extra baggage**”；收费项目不再是登机，但“超重”仍变成“额外行李” |
| M05 | 地铁入口在药店**后面** | “药店**旁边**” | “**behind** the pharmacy” |
| A05 | 明早**通知**能否改期 | “明早再看看” | “We’ll **let you know** tomorrow morning” |

英文→俄文并非全优：B04 的 “I'm leaving Murmansk” 被具体化成 `Я улетаю из Мурманска`（我乘飞机离开），原文没有说交通工具；A03 的“开车到路被封、过不去”译文用了 `не сможем пройти`，读起来更像步行通过。M02 的“哪条地铁线”比原中→俄译得明确一些。

又用同一个 7B 把上述 10 句俄文经英语转成中文，实际输出见 [俄→英→中](evals/travel_dialogue_ru_en_zh_7b_20260929.jsonl)。M05 修正为“药店后面”；B07 最终仍是“携带**额外行李**需要额外支付 2000 卢布”，不是“超重费”；M07 把“无需**出地铁站**”变成“不必**下车**”，引入新错误。结论：英俄方向确有更好的局部结果，但这组实测**不支持直接把现有中俄双向改成英文中转**。现有规则的 `ok/review` 也不是语义准确率。

## 只选一个新模型做对照

推荐 [TranslateGemma 12B 的 MLX 4-bit 转换版](https://huggingface.co/mlx-community/translategemma-12b-it-4bit)，来源是 [Google 原始模型](https://huggingface.co/google/translategemma-12b-it)，专门训练用于翻译。Google [技术报告](https://arxiv.org/abs/2601.09012) 给出其在 WMT24++ 多语言集合上的评测；[原始模型卡](https://huggingface.co/google/translategemma-12b-it) 的汇总 MetricX 为 12B 3.60、4B 5.32（越低越好）。这是跨语言总体结果，**不是我们旅行口语的英俄实测，也不证明它优于 Hy-MT2 7B**。选 12B 是因为此机 16 GB、用户愿意把内存优先留给翻译质量，而该 MLX 量化仓库约 6.66 GB，可直接用已有的 Apple Silicon 推理栈做隔离测试。实际峰值内存和时延下载后再测，不先改默认模型。

[TowerInstruct 7B v0.2](https://huggingface.co/Unbabel/TowerInstruct-7B-v0.2) 也覆盖英语和俄语，但版本较早，许可为 CC BY-NC-4.0 且含 Llama 2 基础许可；这次先不下载。TranslateGemma 4B 更轻，但官方汇总指标低于 12B；本次目标是优先看质量，因此先测 12B。这是选测试对象，不是验收结论。

## 用户在这台 Mac 上下载

转换仓库的固定 revision 是 `f3dcfd54df14672fbcf0731086fb47a797a943ae`，仓库公开且包含两片权重、配置和 tokenizer。模型受 [Gemma 使用条款](https://ai.google.dev/gemma/terms)约束；下载前可先看条款。当前 `.venv-hymt` 有 `huggingface_hub` 和 `hf_xet`，但 `hf` CLI 缺 `click`，所以用已安装的 Python API：

```sh
cd /Users/atria/coding/translator
.venv-hymt/bin/python - <<'PY'
from huggingface_hub import snapshot_download

path = snapshot_download(
    repo_id="mlx-community/translategemma-12b-it-4bit",
    revision="f3dcfd54df14672fbcf0731086fb47a797a943ae",
    local_dir="models/TranslateGemma-12B-4bit",
    max_workers=2,
)
print("下载完成：", path)
PY
```

若网络中断，重跑同一命令会复用已完成文件。下载完成后告诉我即可；我不会查看或轮询下载进度。后续用该模型的**结构化语言代码 chat template**（`en`/`ru`，并可测 `zh`）跑相同固定句，比较严重错译、自然度、耗时与内存，再决定是否值得替换 Hy-MT2。原始模型卡要求 `source_lang_code` 和 `target_lang_code`，不能把普通聊天提示词当作其标准翻译输入。
