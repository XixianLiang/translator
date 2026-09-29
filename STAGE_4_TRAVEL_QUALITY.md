# 旅行翻译质量修订（2026-09-29）

更新：下文记录最初 1.8B 选型与错误分析。当前已在同机比较 7B 并将其设为默认；最新实测、窄句型修正和剩余问题见 [STAGE_4_MODEL_COMPARISON.md](STAGE_4_MODEL_COMPARISON.md)。

目标：先让广州出发、经莫斯科和摩尔曼斯克、前往捷里别尔卡的常见短对话可靠；保留离线和现有 Android→Mac 协议。只对证据明确的实体和意图做确定性修正，其余句子使用本机实测更好的中俄直译模型，并如实提示风险。

## 判断与复现

用户所附“四层”建议的大方向正确：专名、数字等可核对信息应在模型外显式约束和核验。不过“把名字换成 `__PLACE_001__` 就能保证正确”不成立：本机 Argos `zh→en` 实测 `请问__PLACE_001__怎么走？` → `Excuse me, where's PLACE?`，占位符丢失。长度比、回译和否定词检查也只能提供风险信号，不能证明语义正确。P0 的“100% 保证”只能限于代码确实能够验证或拒绝的字段。

真实手机原文 `你好你可以告诉我红场怎么走吗` → 第一跳 `Hello. Can you tell me where the Red Field is?` → 第二跳 `Привет. Не подскажете, где находится Красное поле?`。故这次错误起于中文→英文对专名的误解，英文→俄文忠实放大了错误。直接换 M2M100 418M 的本机样句仍把该地名译错，见 [STAGE_4_MT_COMPARISON.md](STAGE_4_MT_COMPARISON.md)。

其他本机复现：`我从 CAN 飞到 MMK` 第一跳把 CAN 当 `Can`；`特里别尔卡` 成 `Tribella`；`谢列梅捷沃` 成 `Shelmetevo`；俄文 `Красная площадь` 经英语到中文常成“红广场”。混入 `Red Square` 并不总能修复中文句法：`请问 Red Square 怎么走？` 第一跳成 `Excuse me, Red Square, where are we going?`。所以只靠改输入或改输出单词都不够。

## 白名单

采用稳定的实体 ID、严格别名和目标规范名，先收录：`red_square`（红场 / Red Square / Красная площадь）、`moscow`、`murmansk`、`teriberka`、`svo_airport`（谢列梅捷沃机场 / Sheremetyevo / Шереметьево / SVO）、`mmk_airport`（摩尔曼斯克机场 / Murmansk Airport / аэропорт Мурманск / MMK）、`can_airport`（广州白云国际机场 / Guangzhou Baiyun International Airport / аэропорт Гуанчжоу Байюнь / CAN）。捷里别尔卡兼收“特里别尔卡”“特里贝尔卡”和 `Teriberka`；不要因为单个模糊音节就猜地名。机场代码仅匹配独立的大写 `SVO`、`MMK`、`CAN`，俄文听写可识别明确的字母拼读变体；`can` 这个英语助动词绝不当机场。输出代码保持拉丁大写。先不扩充景点、人名、酒店名。

来源：[莫斯科市官方红场俄英名称](https://www.mos.ru/upload/documents/files/7255/pamyatniki-moskvy.pdf)、[谢列梅捷沃机场官方 SVO 页面](https://www.svo.aero/ru/timetable)、[IATA 的 CAN/广州](https://www.iata.org/contentassets/6c6b8373246b4b2db532ff9c89bee5a7/iata_eawb_airportoverview.pdf)、[IATA 的 MMK/摩尔曼斯克机场](https://www.iata.org/contentassets/c33c192da39a42fcac34cb5ac81fd2ea/psc2023-agenda_t2.pdf)、[摩尔曼斯克州旅游站的 Териберка/Teriberka](https://murmansk.travel/en/places/59)。中文“捷里别尔卡”是本产品词库选择，俄文实体是验收基准。

## 本轮实现

1. 新建独立的 `tools/travel_quality.py` 和小型白名单数据，所有四条语言路线共用。保留 ASR 原文，不暗改用户说了什么；内部记下匹配到的实体 ID。最长词优先、边界匹配、避免 “CAN” 误识别。
2. 仅对**单一、明确目的地**的短问路句使用人工审定的整句模板（中↔俄、英↔俄），例如简短的“红场怎么走？”和“Как пройти на Красную площадь?”。另只对严格匹配的“我要去/我想去 + SVO/MMK/CAN + 机场”孤立短句使用机场模板，并保持“我想去”的原意，同时输出规范机场名和原代码；增加时间或其他条件时交给模型。含载送请求、否定、多个目的地或额外条件时交给模型，保留原意和语气。模板使用符合介词和格变化的俄文，如 `как пройти на Красную площадь`、`как добраться до аэропорта Шереметьево`。模板没有英语中转，响应不得伪造 `intermediate_text`；可返回 `translation_method: phrasebook`。
3. 其他句子优先使用 **Hy-MT2 1.8B 4-bit** 本机直译，提示词只含当前原文实际匹配的最长白名单别名；机场代码提示为规范机场名加原代码。不把整张词表塞入每次请求。它没有英语中转，响应省略 `intermediate_text`；如果明确运行旧 Argos 后备链路，中俄才走英语中转，并把**实际送入第二跳**的英文原样放入 `intermediate_text`。模型输出后分别检查目标语言实体和代码；只出现代码但未确认机场名时标 `review`。不要无依据地在译文中追加地名，不要把未知整句包装成已验证译文。必要时返回 `quality_status: review`、简短 `quality_warning`；Android 显示警示及原文，供用户核对。
4. 对来源中的阿拉伯数字、金额、时间和三字机场代码做保真校验。能可靠比较的相同值必须在目标出现；不一致时标记 `review`，不能静默当成成功。中文数字、俄文口语数字和日期歧义暂不声称自动保障。对否定仅做保守的风险提示，不按词面机械改写译文。
5. 保持现有离线运行、路由、Wi-Fi 绑定、请求限额和 UI 双按钮。新增质量状态和方法字段均为可选，旧客户端仍可解析。中转英文只在真正使用该英文作为第二跳输入时显示。

大致调用路径：`ASR → detect_entities(source, route) → maybe_phrasebook → Hy-MT2 direct translation with matched terms → validate_entities_and_literals → JSON`。仅在明确选择旧 Argos 后备链路时执行原来的英译中转；此时展示真实中转英文。四条路线均进行白名单和校验。

## GitHub 复用检查

- 已克隆 [Argos Translate](https://github.com/argosopentech/argos-translate) 和 [CTranslate2](https://github.com/OpenNMT/CTranslate2)，用于既有链路和对照。Argos 官方说明间接翻译会损失质量。
- 已克隆 [Tencent-Hunyuan/Hy-MT2](https://github.com/Tencent-Hunyuan/Hy-MT2) 至 `references/Hy-MT2`，commit `ff1903ecaa724e10951a23c16817a2413c752b35`。[MLX 4-bit 权重](https://huggingface.co/mlx-community/Hy-MT2-1.8B-4bit) 已下载到 `models/Hy-MT2-1.8B-4bit`，权重 SHA-256 `a9cecbc77050b86b2fa3df3a8941d34ed3585cdbcce07bd64b3da289d50537c6`；上游与转换版本模型卡均为 Apache-2.0。本机隔离环境 `.venv-hymt` 已装 `mlx-lm==0.31.3`、`transformers==5.6.0`、`huggingface_hub==1.6.0`。运行时必须从本地路径加载，不从网络拉取。使用模型 chat template 和确定性解码做回归；不要使用未套 chat template 的裸 prompt，它曾把红场生成“Красного Форума”。
- 已克隆 [palimpsest](https://github.com/ianperaltahirujo/palimpsest) 到 `references/palimpsest`，commit `a484c2163fd90d9e4429a53dfaaaddcc614ff85b`，Apache-2.0。其 `src/palimpsest/text/protect.py` 提供实体边界、占位符回填检查，其 `docs/design/protected-entities.md` 强调在统一入口保护实体；可借鉴边界和校验思路。它是西英**在线文档**翻译，不整合整个项目；本机实验说明其占位符策略不能直接复制到本 Argos 中俄链路。若复制具体代码，保留许可及 NOTICE。
- 已试 [M2M100 418M](https://huggingface.co/facebook/m2m100_418M) 的本机转换版；不因模型支持直译就替换现有链路。

## 验收样句和门槛

先保存旧链路输出，再运行固定回归集。至少覆盖：真实手机“你好你可以告诉我红场怎么走吗”、简短“红场怎么走”、俄文“Как пройти на Красную площадь?”、`SVO`/`MMK`/`CAN` 独立代码和中文全称、捷里别尔卡别名、“我不想去红场”不得误套模板、“CAN” 与英语 `can` 区别、一个含 150/15 或 1.5/15 的数值错例、两个地名同时出现时不猜、普通无地名句行为。要求红场和三机场的实体及代码全部通过；对不确定的数字或实体输出明确 `review`，不以流畅错误句冒充成功。其余句子评估流畅性和偏差，不能宣称全部自动正确。用真实 Hy-MT2 本地权重离线跑一次回归，再跑 HTTP 和 Android 构建；主代理检查结果和 UI 警示。

## 新模型小样本实测与选择

在这台 M5 上以 MLX 4-bit、chat template、温度 0 推理，同批短句单次约 0.18–0.52 秒（不含模型加载、Whisper、HTTP），不能据此推断整机端到端时延。以下是本机直接输出，没有人工改写：

| 原文 | 无术语提示或按需术语提示的 Hy-MT2 输出 | 判定 |
| --- | --- | --- |
| 你好你可以告诉我红场怎么走吗 | `Здравствуйте, могли бы вы рассказать, как добраться на Красную площадь?` | 地名正确，句子可理解；术语提示后更自然：`как добраться до Красной площади?` |
| Как пройти на Красную площадь? | `如何前往红场？` | 地名与方向正确 |
| 你能带我去特里别尔卡吗？ | 无提示为 `Трибелку`；提示后 `Можете отвезти меня в Териберку?` | 白名单术语有效 |
| 我想从摩尔曼斯克去特里别尔卡。 | 提示两地名后 `Я хочу отправиться из Мурманска в Териберку.` | 两实体和格变化正确 |
| 明天从CAN飞往SVO。 | 提示两个机场后 `Завтра лететь из аэропорта Гуанчжоу Байюнь (CAN) в аэропорт Шереметьево (SVO).` | 实体及代码正确，俄语时态略不自然 |
| 我不想去红场。 | `Я не хочу ехать на Красную площадь.` | 否定保留 |
| 去红场的车票是150卢布，不是15卢布。 | `Билет на Красную площадь стоит 150 рублей, а не 15 рублей.` | 两数字与否定保留 |

这批结果明显优于旧 Argos 两跳和已测 M2M100，但样本量小，仍须跑完整固定集和语音链路。优先选 Hy-MT2 直译加小白名单、模板及 QA；保留 Argos 作为可显式启用的回退，不在启动失败时静默回退。模型一旦未加载或目标未通过校验，应向用户明确显示，避免错译看起来像成功。
