<h1 align="center">PyREUser3</h1>

<p align="center">
  <a href="https://github.com/dzxrly/PyREUser3/blob/main/README.md">English</a> | 简体中文
</p>

<p align="center">
  <a href="https://pypi.org/project/PyREUser3/"><img alt="PyPI 项目" src="https://img.shields.io/badge/PyPI-PyREUser3-blue"></a>
  <a href="https://pypi.org/project/PyREUser3/"><img alt="PyPI 版本" src="https://img.shields.io/pypi/v/PyREUser3"></a>
  <a href="https://pepy.tech/project/PyREUser3"><img alt="下载量" src="https://static.pepy.tech/badge/PyREUser3"></a>
  <a href="https://github.com/dzxrly/PyREUser3/blob/main/LICENSE"><img alt="许可证" src="https://img.shields.io/pypi/l/PyREUser3"></a>
</p>

PyREUser3 是一个纯 Python 包，用于在 RE Engine 的 `.user.3` 数据库文件和 JSON 之间进行双向转换。

它的发布包名是 `PyREUser3`，安装时可以使用规范化后的名称：

```bash
pip install pyreuser3
```

安装后使用同名 Python 包导入：

```python
from pyreuser3 import REUser3Converter
```

## 功能范围

PyREUser3 当前提供：

- `.user.3` 以及 `.user.3.X64` 这类 `.user.3.*` 变体导出；
- `JSON -> .user.3` 封包；
- 面向其他项目调用的 `REUser3Converter` Python API；
- `pyreuser3` 命令行工具；
- 无需 schema 的单文件与整批布局探测；
- `pyreuser3-web` 本地 Web 导出界面。

PyPI 包不会包含游戏资源、游戏 dump、RE_RSZ 模板、`il2cpp_dump.json`、或特定仓库脚本。调用方需要自己准备与目标游戏版本匹配的数据文件。

## 环境要求

- Python 3.9 或更高版本；
- 与目标游戏和版本匹配的 RE_RSZ schema JSON；
- 导出可读枚举标签和经验证的原生结构时需要 `il2cpp_dump.json`；
- 一个或多个已解包的 `.user.3` 或 `.user.3.*` 文件。

布局探测是例外：`pyreuser3 probe` 只检查 USR/RSZ 容器，不需要 schema 或
`il2cpp_dump.json`。

## 命令行使用

导出 `.user.3` 为 JSON：

```bash
pyreuser3 export \
  -i <输入的-user3-文件或目录> \
  -s <RE_RSZ-schema.json> \
  -o <JSON-输出目录> \
  -p <il2cpp_dump.json>
```

导出完整 repack JSON，然后封回 `.user.3`：

```bash
pyreuser3 export \
  -i <输入的-user3-文件或目录> \
  -s <RE_RSZ-schema.json> \
  -o <repack-JSON-输出目录> \
  -p <il2cpp_dump.json> \
  --json-format repack
```

```bash
pyreuser3 pack \
  -j <输入的-repack-JSON-文件或目录> \
  -s <RE_RSZ-schema.json> \
  -o <user3-输出目录> \
  -p <il2cpp_dump.json>
```

说明：

- `export` 时 `-p/--il2cpp-dump-path` 是必填项，用于生成可读枚举标签；
- `pack` 时 `-p/--il2cpp-dump-path` 是可选项；如果 JSON 中包含枚举名称或可读原生结构，
  需要传入。以 `{"raw": "...", "type": "..."}` 保存的原始字节字段可直接回包。
- `-s/--schema-path` 是唯一的模板参数，必须指向具体 schema JSON 文件，不应传目录。
- `-i`、`-j` 都可以传单个文件或目录，目录会递归处理。

无需加载游戏元数据即可探测单个文件或整个目录：

```bash
pyreuser3 probe -i <输入的-user3-文件或目录>
pyreuser3 probe -i <输入的-user3-文件或目录> --strict -o layout-report.json
```

默认探测采用与 readable 导出相同的安全策略：结构损坏仍会直接失败，只有非规范对齐会记录为
警告。`--strict` 会拒绝任何布局偏差，适合整批语料验证。可选的 JSON 报告会按布局、RSZ
版本和诊断代码汇总结果。

可用 `--user-magic` 和 `--rsz-magic` 覆盖默认 magic，例如：

```bash
pyreuser3 export \
  -i input \
  -s schema.json \
  -o output \
  -p il2cpp_dump.json \
  --user-magic 0x00525355 \
  --rsz-magic 0x005A5352
```

## 本地 Web 界面

启动本地 `.user.3` 导出 Web UI：

```bash
pyreuser3-web --port 8765
```

Web 界面的“树深度”可填写 `auto` 或非负整数；显式整数会直接用于 readable
引用树展开。

默认地址：

```text
http://127.0.0.1:8765/
```

Web UI 只提供 `.user.3` 导出，不提供 JSON 封包。`pyreuser3-web` 已删除仅用于兼容的
`--root-dir` 参数。

## Python API

基本导出和封包：

```python
from pyreuser3 import REUser3Converter

converter = REUser3Converter(
    schema_path="D:/schema/rsz_game.json",
    il2cpp_dump_path="D:/game/il2cpp_dump.json",
)

converter.export_file(
    "input/OtomonData.user.3",
    "json/OtomonData.user.3.json",
)

# 封包只接受完整 repack 文档；readable 导出仅供读取。
converter.export_file(
    "input/OtomonData.user.3",
    "json/OtomonData.user.3.pack.json",
    json_format="repack",
)
converter.pack_file(
    "json/OtomonData.user.3.pack.json",
    "mod/OtomonData.user.3",
)
```

`REUser3Converter`、`User3Exporter` 和 `User3Packer` 均仅接受 `schema_path` 作为
模板参数，`REUser3Converter` 的 `user_magic` 和 `rsz_magic` 仅接受关键字参数。
`REUser3Converter` 会延迟加载 schema 和 il2cpp metadata，并在该 converter
的生命周期内复用。连续执行 readable、repack、pack 或 patch 时，会直接复用缓存，不反复
扫描大型 metadata 文件。源文件的绝对路径、大小或纳秒修改时间变化后缓存会自动失效，
如果调用方以特殊方式原地替换文件，也可以强制清理：

```python
converter.clear_metadata_cache()
```

`patch_directory()` 现在也会让整批文件复用同一个已准备好的 exporter 和 packer，不再为每个
文件重复构造。

也可以不创建 converter、不加载 schema，直接调用容器布局探测 API：

```python
from pyreuser3 import probe_usr_file, probe_usr_path

one_file = probe_usr_file("input/example.user.3")
whole_tree = probe_usr_path("input/natives", policy="strict_probe")
```

不写入 JSON 文件，直接把 `.user.3` 转成内存中的 JSON 兼容 Python 对象：

```python
readable_data = converter.user3_to_json(
    "input/OtomonData.user.3",
    json_format="readable",
)

repack_data = converter.user3_to_json(
    "input/OtomonData.user.3",
    json_format="repack",
)
```

使用 `json_format="readable"` 时返回与 `export_file()` 一致的只读导出结构；使用
`json_format="repack"` 时返回可传给 `pack()` 的完整实例表结构。封回器会拒绝 readable JSON。

枚举字段使用 `[数值] 名称` 标签，标量位标志枚举可展开为标签数组。

### 从 0.8.1 升级到 0.10.x 的破坏性变更

> `repack` 可回包，`readable` 只读。`raw` 保存原始十六进制字节。`RGBA` 指红绿蓝透明度。`NaN` 指非数。

请用同版模板从原始 `.user.3` 文件重新导出 JSON，再套用编辑。用同版 `il2cpp_dump.json` 刷新 `Enums_Internal.json`。

| 项目 | 变更 |
| --- | --- |
| 格式 | `repack` 要求 `"_format": "re_user3_pack_v5"` 和 `"_version": 5`，保留 `_layout.usr` 与 `_layout.rsz_header`。不要仅修改旧文档的版本标记。 |
| 参数 | Python 仅用 `schema_path`（`REUser3Converter` 的 `user_magic`、`rsz_magic` 仅限关键字）。命令行仅用 `-s`/`--schema-path`。`pyreuser3-web` 移除 `--root-dir`。 |
| 字符串 | `String`、`Resource`、`RuntimeType` 零长度导出为 `""`（`readable`）或 `null`（`repack`），单终止符均为 `""`。`C8` 保留 `raw`。新 `Resource` 须登记到 `_usr.resources`。 |
| 数值 | `Color` 用四个 `RGBA` 整数，`Position` 用三个双精度值，`Vec2`/`Vec3` 保留四个浮点。非有限值保留 `raw`，回包拒绝数值型 `NaN` 和无穷大。 |
| 键名与嵌套 | `repack` 按当前模板字段名导出（重名保留 `#1`、`#2` 等编号，模板提供多层前缀时按完整键名导出；切换到字段名变化的新模板时，重导受影响的 JSON）。`readable` 在同版转储校验通过时对按旧规则会冲突的多层结构体恢复嵌套路径，否则保持扁平键。真实 `index` 保留。 |
| 枚举 | 统一按声明位宽与符号解释，未声明时保留原整数。 |
| 曲线 | 已验证 `via.KeyFrame` 导出对象（否则保留 `raw`）。已验证 `LoopCount` 用 `Count`/`High16`（无验证元数据时保留 `raw`）。 |
| `Bitset` | 输出原始置位下标（`readable`）或字数组（`repack`），回包拒绝标签。 |

### 回封文档布局

回包文档 `re_user3_pack_v5`（`"_version": 5`）分别记录自动探测到的
USR 外层布局、RSZ 头族和文件中的真实 RSZ 版本，并保留 resource 与 userdata 依赖表。布局
候选及其读取/回封能力状态集中声明在 `pyreuser3/usr_layouts.py`，RSZ 字段定义来自传入的
REFramework 兼容模板。`repack` 格式版本 `5` 与下方游戏文件物理版本彼此独立。已验证的
现代头族接受通过完整结构校验的 RSZ v4+ 文件，并原样保留版本号，不再固定为 MHWS 的版本
16。这个头族中的 offset 数值仍以 RSZ 段为基准，但 userdata 与 data 的目标位置按整个文件
的绝对 16 字节边界对齐。readable 导出会接受仅对齐偏差，probe API 则把它们报告为结构化
警告，repack 导出会把同一诊断写入 `_warnings`，并通过 `_unsupported` 阻止未经验证的布局
被封回。实验性的物理 H28 与 legacy RSZ v3 候选暂时只读，获得真实样本并完成逐字节回封
验证后才能启用 repack。

定长 RE Engine 值类型由与游戏无关的声明式编解码注册表处理，不按游戏名单启用。当前
支持 `via.Int2`、`via.Uint2`、`via.Int3`、`via.Uint3`、`via.Int4`、`via.Uint4`、
`via.Range`、`via.RangeI`、`via.Sphere` 和 `via.KeyFrame`（同时覆盖标量与数组），
以及匹配布局的 `via.AnimationCurve` 和 `via.AnimationCurve3D` 原生 `LoopCount`。
整数向量的 JSON 键对二维使用 `x` 和 `y`，三维增加 `z`，四维再增加 `w`，例如
`{"x": 10, "y": 20}`。匹配的值导出为命名 JSON 对象，例如 `via.Sphere` 为
`{"pos": [1.0, 2.0, 3.0], "r": 4.0}`。只有当前 `il2cpp_dump.json` 精确验证其值类型
父类、布局标记（若存在）、运行时装箱大小、成员名称、成员类型和成员偏移，并且模板
独立一致地声明字段类型、原始类型、文件字节长度和所需对齐（三维与四维整数向量为
`4`，`via.KeyFrame` 为 `16`）时，编解码才会启用。文件字节长度与运行时装箱大小分开
判定，例如 `via.Int3`（以及 `via.Uint3`）要求文件内为 12 字节，而转储中的运行时
装箱大小可为 28 字节或按 8 字节对齐的 32 字节。未知类型、布局不匹配或缺少验证元数据
的字段按声明长度等长保留 `raw` 十六进制字节（`{"raw": "...", "type": "..."}`），
回包时校验字节长度，无需验证元数据即可回包。`Struct` 字段的 `size=1` 属于模板占位，
缺失、空定义或达到嵌套上限（4 层）的元素无法确认字节宽度并会报错，空数组照常支持。

部分现代文件会用有符号 `-1` 明确表示空 `Object` 引用。`readable` 会将空引用 `0` 和
`-1` 输出为 JSON `null`，`repack` 保留原始引用编号并继续拒绝其他非法引用。超过一百万
项的定长数组会紧凑保存为 `_raw_array_count` 和 `_raw_array_hex`。`_raw_array_hex`
只包含首项到末项的实际跨度（含项间填充），元素计数后的初始对齐填充由读写过程重新计算，
并在回包前校验长度。

批量处理目录：

```python
from pyreuser3 import REUser3Converter

converter = REUser3Converter(
    schema_path="D:/schema/rsz_game.json",
    il2cpp_dump_path="D:/game/il2cpp_dump.json",
)

export_result = converter.export_directory(
    "D:/game/unpacked",
    "D:/game/json",
    json_format="repack",
)

pack_result = converter.pack_directory(
    "D:/game/json",
    "D:/game/mod",
)

print(export_result)
print(pack_result)
```

修改后稳定封回时，建议使用 `patch_file()` 或 `parse_pack_file()`。这类流程使用完整实例表 JSON，能减少引用关系丢失的风险：

```python
from pyreuser3 import REUser3Converter

converter = REUser3Converter(
    schema_path="D:/schema/rsz_game.json",
    il2cpp_dump_path="D:/game/il2cpp_dump.json",
)

def patch(data, source_path):
    # data 是完整实例表结构。可以原地修改，也可以返回新的 JSON 树。
    return None

converter.patch_file(
    "input/example.user.3",
    "output/example.user.3",
    patch,
)
```

## 常见注意事项

- schema JSON、`il2cpp_dump.json` 和 `.user.3` 文件应来自同一个游戏版本；
- PyREUser3 不负责生成 RE_RSZ 模板，也不负责解包游戏 pak；
- 不要在公开 issue 中上传受版权保护的原始游戏文件；
- 如果遇到转换失败，请保留完整命令、Python 版本、PyREUser3 版本和异常堆栈。

## 从源码构建

安装构建工具：

```bash
python -m pip install -U build twine
```

生成源码包和 wheel：

```bash
python -m build
```

检查发布文件：

```bash
python -m twine check dist/*
```

先上传到 TestPyPI：

```bash
python -m twine upload -r testpypi dist/*
```

确认无误后上传到 PyPI：

```bash
python -m twine upload dist/*
```

## 许可证

MIT License。
