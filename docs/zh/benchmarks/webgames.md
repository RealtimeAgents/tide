<!-- translated from 002c0bdb865e -->
# WebGames

[WebGames](https://arxiv.org/abs/2502.18356) 为使用浏览器的 agent 准备了 150 个小挑战：大约 50 种，每种另有简单和困难两个版本。一个挑战就是一个网页，解开之后会显示一个密码。人能解开 95.7%。

```bash
uv run adapters/convert.py webgames --list
uv run adapters/convert.py webgames --output temp/webgames
uv run tide human --task temp/webgames/frog-crossing-easy
uv run adapters/convert.py webgames --output temp/webgames-all --all
```

第一次运行之前，Tide 在一个[镜像](../write_a_task.md#a-server-in-a-linux-image)里构建这些网页，Node 的版本是固定的，软件包按仓库的锁定文件安装。这需要几分钟和网络，只需一次。

**有哪些任务。** 默认是 24 个要求 agent 及时行动的任务：`click-cubed`、`patience`、`bullseye`、`herding`、`brick-buster`、`frog-crossing`、`button-hold` 和 `block-stack`，每个还有 `-easy` 和 `-hard` 两种。作者给每个挑战在五个领域里各定了权重（见他们仓库里的 `analysis/webgames_categories.csv`），这些挑战在“实时响应”（real-time responsiveness）领域都有权重。`--all` 把其他领域的也加上，一共 130 个。`task.toml` 的 `[metadata.origin]` 里写有权重。

有 20 个没有收录，依据是网页源代码里的内容（[`adapter.py`](../../../adapters/webgames/adapter.py)）。它们需要文件对话框、下载的文件、打印机、多个标签页、手机、Google 的验证码，或者浏览器的后退按钮。`prompt-defender` 要看的则是，agent 在几个密码里报告哪一个。

**得分。** 原版在 agent 的回答里找密码。这里的 agent 不用文字回答：只要密码在网页上看得见，也就是在窗口之内、没有被东西遮住，任务就算完成。

**这里有什么不同**

- **时限。** 原版限制步数，一共 20 步。这里一个任务有 300 秒，相当于每步 15 秒。论文里的人做完分给他们的全部挑战大约用了 80 分钟，平均每个一分半钟。
- **开始。** 用户说完话之前，网页一直等着。
- **种子。** `Math.random` 使用固定的种子，所以同一个种子总是产生同样的挑战。原版每次运行都不同。
- **agent 看到什么**：只有画面。原版的 agent 还能得到带编号的网页元素。
- **文字**用的是原版的提示词，去掉了网址和“报告密码”的要求。

因此，这里的得分与作者的含义相近，但不是同一种测量。作者在这 24 个任务上的得分在他们的仓库里（`analysis/outputs2/11_model_category_performance.csv`），每个挑战按它在这个领域的权重计算：2025 年 5 月最好的模型是 46%。哪个模型解开了哪个挑战，也能在那里查到。

**原版的已知问题。** `bullseye`、`herding` 和 `brick-buster` 每画一帧就移动一步，所以如果电脑每秒画不到 60 帧，它们就会变慢。`frog-crossing` 提示 “Press R to restart”，但这个按键并不存在，要重新加载网页（F5）才行。在 `stock-market` 里点了广告，就再也回不去了。

作者以 Apache License 2.0 发布它。

```bibtex
@article{thomas2025webgames,
  title   = {WebGames: Challenging General-Purpose Web-Browsing AI Agents},
  author  = {Thomas, George and Chan, Alex J. and Kang, Jikun and Wu, Wenqi and Christianos, Filippos and
             Greenlee, Fraser and Toulis, Andy and Purtorab, Marvin},
  journal = {arXiv preprint arXiv:2502.18356},
  year    = {2025}
}
```
