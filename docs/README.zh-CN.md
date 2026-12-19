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
  需要传入。旧版 `{"raw": "..."}` 结构值无需 il2cpp 仍可封回；
- `-s/--schema-path` 必须指向具体 schema JSON 文件，不应传目录；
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

Web UI 只提供 `.user.3` 导出，不提供 JSON 封包。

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

`REUser3Converter` 会延迟加载 schema 和 il2cpp metadata，并在该 converter 的生命周期内复用。
连续执行 readable、repack、pack 或 patch 时，不再反复扫描大型 metadata 文件。源文件的绝对
路径、大小或纳秒修改时间变化后缓存会自动失效；如果调用方以特殊方式原地替换文件，也可以强制
清理：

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

### 0.10.0 的破坏性变更

`Enums_Internal.json`、`readable` 和 `repack` 现在都按枚举底层类型声明的位宽和符号解释数值。
例如，同一位模式 `0xB6EA5200` 在有符号 32 位枚举中为 `-1226157568`，在无符号 32 位
枚举中为 `3068809728`。`_Fixed` 也遵循此规则。缺少可识别的声明时保留原始整数。

请重新导出枚举表和受影响的 JSON，更新按数值关联数据的脚本。回封时保留原始位模式。

### 从 0.8.1 升级到 0.9.x 的破坏性变更

请使用 RSZ_Generator 为目标游戏版本生成的更新模板，采用 `Keys`、`LoopCount`、
`RequestSetIndex` 等规范字段名。用同一份模板从原始 `.user.3` 文件重新导出受影响的 JSON
并回封，同时按下文的字段名和值格式更新相关脚本。

#### 关键帧与循环次数

> `via.KeyFrame` 是 RE Engine 的关键帧结构，`LoopCount` 是曲线的循环计数字段。
> `Value` 是曲线值（32 位单精度浮点数）。`CurveType` 是插值类型，使用有符号 16 位
> 整数表示，未知枚举值也按原数值保留。`Time` 是时间，`InNormalY`、`InNormalX`
> 是入切线分量，`OutNormalY`、`OutNormalX` 是出切线分量。这五个值均为 16 位
> 半精度浮点数。二进制采用小端字节序，每对切线分量先存 Y，再存 X。
> `Count` 是循环次数，`High16` 保存原字段的高 16 位，两者都是 0 到 65535 的整数。

`readable` 和 `repack` 中的单个关键帧和数组元素都按下例导出。
模板须声明 `type=KeyFrame`、`original_type=via.KeyFrame`、`size=16`、`align=16`，
并通过同版 `il2cpp_dump.json` 的布局校验。布局不匹配或帧内含非有限浮点数时，
整帧以 `raw` 保留原始字节。

```json
{
  "Value": 1.5,
  "CurveType": 2,
  "Time": 0.25,
  "InNormalY": 0.0,
  "InNormalX": -1.0,
  "OutNormalY": 0.0,
  "OutNormalX": 1.0
}
```

`readable` 只供查看，默认将浮点数舍入到小数点后四位。在 `user3_to_json()` 中传入
`round_floats=False` 可查看完整精度。`repack` 保留原始精度。要修改曲线，请编辑
`repack` 中的字段，并将完整文档传给 `pack()`。

`via.AnimationCurve`、`via.AnimationCurve3D` 及其直接子类在模板中具有匹配的曲线布局时，
`LoopCount` 仍占四字节，例如 `{"Count": 3, "High16": 0}`。回封时两项都要保留。
修改循环次数只需改动 `Count`，让 `High16` 保持原值。

原生循环计数处理要求字段名精确匹配 `LoopCount`。JSON 键名沿用所选模板中的字段名，
包括 `v2` 等尚未识别的占位名。

#### Bitset 输出

PyREUser3 不再为 `ace.Bitset` 或 ``ace.Bitset`1<T>`` 推断名称。即使 `T` 是已知枚举，
位下标的业务含义也交给下游解释。普通枚举、固定 ID 和标量 Flags 的格式不变。
回封器不再接受旧版 Bitset 标签。

> `_BitIndices` 从零开始，按升序列出所有置位的绝对下标。第一个 32 位字的最低位
> 是第 0 位，第二个字从第 32 位开始。`_MaxElement` 记录声明容量，超出容量的置位也会保留。
> `_WordCount` 记录实际字数，空数组 `[]` 和单个零字 `[0]` 分别对应 0 和 1。

以单字 `0x6A`（十进制 106）为例，只读的 `readable` 在原字段下保留实际类名。

```json
{
  "_StageBit": {
    "ace.Bitset`1<app.FieldDef.STAGE>": {
      "_BitIndices": [1, 3, 5, 6],
      "_MaxElement": 7,
      "_WordCount": 1
    }
  }
}
```

> `repack` 实例中的 `_class` 记录实际类型，`fields` 保存原始字段。
> `_Value` 是原始 32 位无符号整数数组，保留所有零字，包括末尾的填充字。

下面摘录同一 Bitset 在 `repack` 实例表中的内容。回封时需传入完整的 `repack` 文档。

```json
{
  "_class": "ace.Bitset`1<app.FieldDef.STAGE>",
  "fields": {
    "_Value": [106],
    "_MaxElement": 7
  }
}
```

### 回封文档布局

新的 repack 文档格式为 `re_user3_pack_v3`，它会分别记录自动探测到的
USR 外层布局、RSZ 头族和文件中的真实 RSZ 版本，并保留 resource 与 userdata 依赖表。布局
候选及其读取/回封能力状态集中声明在 `pyreuser3/usr_layouts.py`，RSZ 字段定义仍来自传入的
REFramework 兼容模板。已验证的现代头族接受通过完整结构校验的 RSZ v4+ 文件，并原样保留
版本号，不再固定为 MHWS 的版本 16。这个头族中的 offset 数值仍以 RSZ 段为基准，但 userdata
与 data 的目标位置按整个文件的绝对 16 字节边界对齐。readable 导出会接受仅对齐偏差，probe
API 则把它们报告为结构化警告；repack 导出会把同一诊断写入 `_warnings`，并通过
`_unsupported` 阻止未经验证的布局被封回。实验性的物理 H28 与 legacy RSZ v3 候选暂时只读，
获得真实样本并完成逐字节回封验证后才能启用 repack。v1 和 v2 文档仍可识别以便诊断，但由于
缺少必要的布局元数据，封回前必须从源文件重新导出为 v3。

定长 RE Engine 值类型由与游戏无关的声明式 codec 注册表处理。当前支持
`via.Int2`、`via.Uint2`、`via.Range`、`via.RangeI`、`via.Sphere` 和 `via.KeyFrame`
（同时覆盖标量与数组），以及匹配布局的 `via.AnimationCurve`、`via.AnimationCurve3D`
原生 `LoopCount`。
只有当前 il2cpp dump 精确验证其值类型父类、boxed size、成员类型和成员偏移，并且 schema
中的原始类型与 payload size 也一致时，codec 才会启用。匹配的数据会导出为命名 JSON 对象，
例如 `{"x": 10, "y": 20}` 或 `{"pos": [1.0, 2.0, 3.0], "r": 4.0}`。
布局信息缺失或不匹配时，标量和数组元素会以 `raw` 保留原始字节，供无损回封。

部分现代文件会用有符号 `-1` 明确表示空 `Object` 引用；repack 会原样保留这个哨兵，同时继续
拒绝其他不存在的实例 ID。超过一百万项的定长数组会紧凑保存为 `_raw_array_count` 和
`_raw_array_hex`。这种表示不提供逐项可读性，但能够无损回封、避免展开数百万个 Python 整数，
并会在封包前校验 count 与 payload 长度是否匹配。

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
