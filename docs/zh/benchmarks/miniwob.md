<!-- translated from cfc661f30db0 -->
# MiniWoB++

[MiniWoB++](https://miniwob.farama.org) 由许多 160 × 210 像素的小网页组成，每个网页只有一件事要做：点一个按钮、填一张表单、拖动一个图形、找一封邮件。要求写在顶部的黄色框里，随种子变化。一个网页给 7 到 30 秒，多数是 10 秒。

**它是实时的吗？** agent 思考时倒计时照走，但大多数网页本身是静止的。有五个网页里有东西会动，或者需要等待：`button-delay`、`chase-circle`、`moving-items`、`simon-says` 和 `stock-market`。它们的 `task.toml` 里写有 `moves = true`。

```bash
uv run adapters/convert.py miniwob --list
uv run adapters/convert.py miniwob --output temp/miniwob
uv run tide human --task temp/miniwob/click-test
uv run adapters/convert.py miniwob --output temp/miniwob-60 --set limit_s=60     # 几乎每个网页都给一分钟
```

即使延长了时限，`chase-circle` 和 `moving-items` 仍会在十秒后自己结束，`stock-market` 也不再有新的价格。

**有哪些任务。** 130 个网页中的 127 个。没有收录 `hover-shape`，因为在那里无论做什么都得不到奖励；也没有收录 `click-pie` 和 `click-pie-nodelay`，因为在现在的 Chrome 里，它们的菜单展开后就不接受点击。仿航空公司网站的网页（`flight.*`）也不收录：它们更大，按表单中填对的字段所占的比例判分。

**得分**是网页自己的奖励，去掉其中按时间扣的分。它必须等于 1，与 MiniWoB++ 程序库的 `get_binary_reward` 相同，大多数论文用的就是这个函数。有八个网页的奖励表示答案有多接近，几乎不会等于 1。这些网页要求达到 0.8 到 0.95，`chase-circle` 和 `moving-items` 要求 0.5。程序库让使用者自己定这个值，我们定的值和理由写在 [`adapter.py`](../../../adapters/miniwob/adapter.py) 里。判分结果的 `results` 里有网页的 `reward`（已按时间扣分）和 `raw_reward`（未扣分），可以用来按别的方法计分。

**这里有什么不同**

- **大小。** 网页显示在屏幕中央，在 Tide 的 Linux 桌面上放大到四倍。它直接按这个大小绘制，不是把图像拉大；点击和按键的效果不变。只有 `choose-list` 和 `form-sequence-3` 的列表展开后字很小，因为那是浏览器自己画的。
- **agent 看到什么。** 只有画面。程序库还提供文字形式的要求和网页的元素，许多已发表的结果用到了它们。这里的用户说的是“照网页顶部黄色框里的话做”，因为开始之前框里还没有字。
- **开始。** 用户说完话，倒计时就开始，不需要点 START。第一次回答之后就结束，网页不会再开一轮。
- **时钟。** 与程序库一样，网页不等 agent。对较慢的模型来说，十秒只够 `look` 两三次。程序库没有设置时限的选项；`limit_s` 直接修改网页里保存时限的变量。
- **五句话。** `email-inbox-nl-turk` 和 `email-inbox-forward-nl-turk` 的要求是由人写的，其中五句把两个名字写反了：照着做，反而会被判错。这里改成了网页真正要的内容。
- **种子**交给网页自己的随机数生成器，与程序库的 `reset(seed=...)` 相同。

因此，如果 agent 只看像素，并且在网页自己的时限内操作，这里的成功率与论文测的是同一件事。用了 `limit_s`，就可以与同样放宽时限的结果比较。

作者以 MIT 许可证发布它。

```bibtex
@inproceedings{liu2018reinforcement,
  author    = {Evan Zheran Liu and Kelvin Guu and Panupong Pasupat and Tianlin Shi and Percy Liang},
  title     = {Reinforcement Learning on Web Interfaces using Workflow-Guided Exploration},
  booktitle = {International Conference on Learning Representations (ICLR)},
  url       = {https://arxiv.org/abs/1802.08802},
  year      = {2018}
}
```
