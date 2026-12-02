---
name: english-speech-practice
description: 把报告, 项目, 答辩(viva), 演示或面试要讲的内容写成简单英语的跟读演讲稿, 重点词和重点句反复出现, 并可用火山 TTS 合成带跟读空白的练习音频. 用于"帮我准备英文演讲/答辩""做跟读材料""把这部分做成练习音频"等请求; 双人讲解对话用 dmu-dialogue, 视频用 concept-video.
---

# 英语演讲跟读材料

目标是让英语还不熟练的讲者能**照着讲出自己的工作**: 先听懂, 再跟读重点词和重点句, 最后整段跟讲. 它是练口语的工具, 不是朗读原文.

## 1. 读资料, 定范围

- 读用户的报告, 代码, 结果文件和已有讲稿. 事实和数字以原始结果为准, 逐个核对, 不凭记忆写.
- 同一个数字在两处来源不一致时, 讲稿只说不会被质疑的部分, 例如只说 "rose to 2.70" 而不说起点, 并在稿末数字表里写明差异.
- 内容多时分成几篇, 每篇讲一个主题(例如"评估方法""三项改动"), 每篇 15 到 25 分钟音频. 用户说"下一段"时, 接着上一篇的结构往下讲; 拿不准指哪段就按报告顺序推断, 并在回复里说明是推断.

## 2. 写稿

每篇分 6 到 10 段, 再加一段"完整演讲". 每段固定五轮, 用 `scripts/build.py` 从 `parts.json` 生成, 不手写 JSON:

1. **讲者**讲一小段: 第一人称, 4 到 8 个短句, 60 到 110 词. 先给真实例子再给术语.
2. **Coach** 念重点词, 每个两遍: "Key words. The end token. The end token. ..."(3 到 5 个).
3. **Coach** 念重点句两遍: "Key sentence. X. Once more. X."
4. **讲者**慢速示范另一句关键句.
5. **Coach** 再念一遍: "Again. X."

最后一段把各段讲稿原样连起来, 加一句结尾("Thank you. I am happy to take questions."), 用来整段跟讲.

写法:

- B1 水平英式英语, 短句, 常用词. 一句一个意思. 避免从句套从句.
- 数字写成读法: `two point five one`, `one hundred and sixty`, `eighteen per cent`. 代码名换成口语: `EOS` 说 "the end token", `UNK` 说 "an unknown-word token".
- 每段讲"是什么, 为什么, 结果多少", 结果用真实数字和真实例子(输入, 改前回答, 改后回答).
- 重点句选老师最可能追问, 讲者最需要脱口而出的句子.
- `notes.md` 写稿末附录(不朗读): 中英重点词表; 有代码时写每项改动在代码里的位置; 数字对照表(含来源和不一致处).

`parts.json` 格式:

```json
{
  "title": "My three changes",
  "speaker": "Yang",
  "parts": [
    {"title": "Change one: cut at the first end token", "title_zh": "改动一: 在第一个结束符处截断",
     "speech": "The first change is simple. ...",
     "words": ["To cut", "The first end token"],
     "sentence": "I cut the reply at the first end token.",
     "model": "I keep only the words before the first end token."}
  ],
  "closing": "Those are my three changes. Thank you. I am happy to take questions."
}
```

```bash
python3 scripts/build.py <out_dir>
```

读 `<out_dir>/parts.json` 和可选的 `<out_dir>/notes.md`, 写出 `listening_dialogue.json` 和 `listening_dialogue.txt`, 并打印每段词数和重点词出现次数. 每段讲稿超过 120 词就拆段.

只要稿子时到此为止, 把 txt 发给用户, 问要不要合成音频.

## 3. 合成音频

合成要调用收费的火山语音服务. 用户在当次对话里明确要音频, 或正在继续已同意合成的系列, 才合成; 否则先问.

```bash
python3 scripts/synth.py <out_dir> --env-file <含 TTS_VOLC_APP_ID 和 TTS_VOLC_ACCESS_KEY 的文件>
```

- 凭据也可直接放在环境变量里. 只读这两个键, 不打印, 不复制进任何产出.
- 默认音色: 讲者 Russell(`en_male_russell_uranus_bigtts`), Coach Charlotte(`en_female_authoritative-british_uranus_bigtts`), 火山 `seed-tts-2.0`. 语速: 讲稿 -15, 重复 -22. 用户嫌快或嫌慢时用 `--rate-speech`, `--rate-repeat` 调.
- 每个被重复的词或句后面留静音, 长度为它本身的 1.1 倍加 0.5 秒, 听者不用按暂停就能跟读.
- 每个片段按请求内容缓存在 `<out_dir>/.build/audio/`, 失败只重试失败的片段. 改一句只重合成那一句.
- 输出: `listening_dialogue.mp3`, 带时间点的 `listening_dialogue.txt`, `listening_dialogue_chapters.json`, `listening_dialogue_cues.json`, `script-metadata.json`. 时间由实际解码的采样数计算, 不按字数估.
- `--offline` 只用缓存, 有片段未缓存就报错, 用于不花钱地重新拼接.

## 4. 检查与交付

- `synth.py` 结束时会检查: mp3 能完整解码, 发言时间顺序且不重叠, 章节首尾相接, 并列出语速异常(每字符秒数最快和最慢)的片段. 有异常就看那几句.
- 没有亲耳听过, 就说"未试听", 不说发音已验证. 请用户报读错的时间点, 只重做那一句.
- 用 SendUserFile 发 mp3 和 txt. 回复里给章节时间表(时间, 中文标题, 重点句), 一句话说怎么练: 先在每个空白处跟读, 最后从"完整演讲"开始整段跟讲, 熟了关掉声音自己讲.
- 文件放在用户资料库对应项目的 `notes/<topic>-<YYYY-MM-DD>/` 下, 并更新该库的索引.
