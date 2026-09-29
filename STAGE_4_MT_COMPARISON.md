# 阶段 4 直译模型对照（2026-09-29）

上一轮 Android 实机的 `zh-ru` 路线将「红场」译成 `Красное поле`，而地名应为 `Красная площадь`。Argos `zh→en` 第一跳输出 `Red Field`，因此比较直接中俄翻译模型。

## 候选和本机检查

- [Meta M2M100 418M](https://huggingface.co/facebook/m2m100_418M)：模型卡标 MIT，支持中俄直接方向。
- [OpenNMT/CTranslate2](https://github.com/OpenNMT/CTranslate2)：MIT；克隆在 `references/CTranslate2`，commit `639afb3c4141a1146af476dd00af3102d60fcbfc`；官方 `docs/guides/transformers.md` 有 M2M100 翻译 API 范例。
- [gn64/M2M100_418M_CTranslate2](https://huggingface.co/gn64/M2M100_418M_CTranslate2)：MIT 标记、Meta 基模的 int8 转换版；克隆在 `references/M2M100_418M_CTranslate2`，commit `18e406c615ef2991fa74d53734bf66b0a6b10cb4`，`model.bin` 约 468 MiB，SHA-256 为 `a1826980fc5c037e69c7ac94fcb56c03001a66f380eb71863cc0a3879e71421b`。本机单独 `.venv-mt` 安装 CTranslate2、Transformers、SentencePiece，仅用于评测，不并入现有运行环境。
- [tkarim45/offline-speech-translator](https://github.com/tkarim45/offline-speech-translator)：MIT；克隆在 `references/offline-speech-translator`，commit `295071ff8537e7574af36241a9ad5831da198bc4`；其 CTranslate2 NLLB 适配代码可作 API 参考，但 ASR 限英语，不适合整体移植。

## 首轮输出

| 原文 | M2M100 直译 | 结论 |
| --- | --- | --- |
| 你好，你可以告诉我红场怎么走吗？ | `Здравствуйте, можете ли вы рассказать мне, как идет красная площадка?` | 地名仍错；“怎么走”也不自然 |
| Здравствуйте, как мне пройти на Красную площадь? | `您好,我如何到达红色广场?` | 能理解方向，未采用中文惯用地名「红场」 |
| 最近的地铁站怎么走？ | `Как добраться до ближайшей станции метро?` | 可用 |
| Где ближайшая станция метро? | `最接近的地铁站在哪里?` | 可理解 |

本机以 CTranslate2 CPU int8、4 线程、beam 4 测试，每句推理约 0.2–0.5 秒（不含首次载入）。这个小样本不足以证明总体质量，但足以否决“直接替换能修好红场错误”的假设。当前继续使用 Argos，并在界面展示真实中转英文方便查错。后续可评估更合适的许可明确模型或地名词表，但必须拿旅行场景样句复测。
