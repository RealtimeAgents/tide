<!-- translated from c98ba9ad8992 -->
# 测试自己的产品

你做了一个能自己操作电脑的应用，就像 Skydive 那样，想知道它在实时任务上表现如何。这一页带你从头走到一份可以公开的成绩。每一步都附有详细说明的链接。

## 1. 准备

你需要一台装有 Tide 的 Linux 电脑（[要求](get_started.md#what-you-need)）。如果测的是 Mac 应用，还需要一台 Apple 芯片的 Mac：Linux 电脑能通过 SSH 免密码连上它，并且它有 60 GB 空闲空间。用你平时工作的那台就行：你的应用在虚拟机里运行，不会改动 Mac 本身。Windows 应用在这台 Linux 电脑的虚拟机里运行（[要求](direct.md#on-windows)）。

```bash
git clone https://github.com/RealtimeAgents/tide.git
cd tide
cp accounts.example.yaml accounts.yaml
```

在 `accounts.yaml` 里写明用哪个账号调用模型：ChatGPT 套餐，或者 OpenRouter 的 key（[账号](direct.md#run-a-task)）。

## 2. 描述你的产品

建一个文件夹，放四个文件。如果你的应用可以用一条命令接收任务，这些就够了：

```
my-product/
  product.yaml
  install.sh
  start.sh
  run.sh
```

```yaml
# product.yaml
name: my-product
version: 1.4.0
source: https://github.com/me/my-product
applications: [/Applications/My Product.app]
permissions: [accessibility, screen]      # 用户会允许它的权限
models:
  openrouter: openai/gpt-6.1-terra        # 它接受的每种账号各用哪个模型
```

```bash
# install.sh：制作虚拟机镜像时运行一次
set -eu
curl -fsSL -o /tmp/my.zip https://github.com/me/my-product/releases/download/v1.4.0/MyProduct.zip
ditto -x -k /tmp/my.zip /Applications
```

```bash
# start.sh：每一局开始前运行。做用户在首次打开时会做的事：登录、选模型
set -eu
defaults write com.me.my-product model "$TIDE_MODEL"
open -g -a "/Applications/My Product.app" --env OPENROUTER_API_KEY="$OPENROUTER_API_KEY"
```

```bash
# run.sh：用户每说一句话时运行。你的产品做完后返回
exec "/Applications/My Product.app/Contents/MacOS/my-product" do "$TIDE_INSTRUCTION"
```

多数应用没有这样的命令。可以从 Tide 自带的产品里找一个相近的来改，它们在 [`tide/direct/products/`](../../tide/direct/products)：

| 你的产品能通过什么接收任务 | 参考 |
| --- | --- |
| 一条命令 | `lighten` |
| 本机上的 socket 或服务 | `freefall` |
| 只有窗口里的文本框 | `airglide` |
| 窗口里其实是网页，例如 Electron 应用 | `anydive` |

产品按你发布的样子来测。如果它在继续之前会先问用户，请让它[去问 Tide 的用户](direct.md#when-a-product-asks-first)，不要把提问关掉。其他文件和全部变量见[添加产品](direct.md#add-a-product)。在 Linux 或 Windows 上运行的产品见[Linux 上的产品](direct.md#a-product-on-linux)和[Windows 上的产品](direct.md#a-product-on-windows)，那样不需要 Mac。

## 3. 先试一个任务

```bash
uv run tide setup --agent ./my-product --env mac:my-mac      # 第一次会下载 macOS，24 GB
uv run tide run --agent ./my-product --env mac:my-mac --task examples/tasks/tea
uv run tide view jobs                                      # 看录像，以及说了什么、什么时候完成
```

如果它没有任何动作，看这一局文件夹里的 `agent/start.log` 和 `agent/run.log`：你的脚本输出的内容都在里面。加上 `--vnc` 可以实时观看。

## 4. 跑一个基准

把 [Realtime-Bench](https://github.com/RealtimeAgents/Realtime-Bench) 的 15 道任务放在 Tide 的文件夹旁边。`--bench` 后面写它们的路径；在 Realtime-Bench 自己的文件夹里，任务已经装好，写 `--bench realtime-bench` 即可：

```bash
git clone https://github.com/RealtimeAgents/Realtime-Bench.git ../Realtime-Bench
uv run tide run --agent ./my-product --env mac:my-mac --bench ../Realtime-Bench/tasks --seed 1 -k 3
uv run tide report jobs/JOB
```

`--seed 1` 生成的内容与排行榜使用的相同。`-k 3` 让每道任务跑三次，因为只跑一次说明不了什么：同一个产品常常这次通过、下次不通过。[另外十四个基准](benchmarks/README.md)也可以这样跑。每次只跑一局，跑的时候不要让 Mac 做别的事：电脑忙的时候，你的产品会变慢。

这些数字的含义见[得分](direct.md#the-score)；哪些算产品的、哪些不算，见[什么算产品的问题](direct.md#what-counts-against-the-product)。

## 5. 公开成绩

把所有内容装进一个包：得分、每一局的录像、你的产品文件夹，以及运行环境。

```bash
uv run tide pack jobs/JOB
uv run tide upload packages/PACKAGE.tar.gz
```

上传之前请先把包看一遍：里面有每一局的屏幕画面（[提交之前](package.md#before-you-hand-it-in)）。`tide upload` 把它提交到排行榜。它要求 15 个任务各运行三次，传完会打开一个网页，请你说明自己是谁（[详细说明](package.md#hand-it-in)）。有问题请写信到 **realtime-agents@utlists.utexas.edu**。

拿到这个包的人都可以用 `tide verify` 核对，也可以用包里的产品文件夹重跑其中几局。如果你自己公布这些数字，请写明产品的版本、使用的模型，以及包里写着的 Tide 版本。
