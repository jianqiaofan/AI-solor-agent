# 子模块 1：荷载 + SAP2000

这一步在业务上是一次结构计算，目录内分成两个可以单独运行的程序。荷载不依赖 SAP2000；SAP2000 只读已经生成的 `loads.json`。

```text
loads_sap2000/
  loads/                 # python -m loads
    pipeline.py          # 串接计算工具的位置
    tools/               # 荷载计算公式放这里
    tests/
  sap2000/               # python -m sap2000
    runner.py            # 打开模板、写入荷载、运行、读回结果
    skill/               # 放置你提供的 SKILL.md
    templates/           # SAP2000 模板模型
    tests/
```

共享合同在仓库的 `contracts/schemas/`。

## 荷载

在本目录执行：

```text
python -m loads run -i ..\..\fixtures\design_case.sample.json -o ..\..\projects\SAMPLE\r0\loads.json
```

命令计算组件自重、速度风压和屋面雪荷载，并写出 `loads.json`。计算公式在 `loads/tools/`。输入案例的 `status` 必须是 `confirmed`，风速时距必须是 `3 s gust`。

## SAP2000

把建模 skill 存为 `sap2000/skill/SKILL.md`，模板模型放到 `sap2000/templates/`。实现写在 `sap2000/runner.py` 的 `run_analysis`。

若希望在 Cursor 对话里自动用到这份 skill，再复制一份到仓库的 `.cursor/skills/sap2000-modeling/SKILL.md`。`.cursor/skills/` 是项目技能的加载位置，子系统目录里的副本随本模块一起保存。

```text
python -m sap2000 run ^
  -i ..\..\projects\SAMPLE\r0\design_case.json ^
  -l ..\..\projects\SAMPLE\r0\loads.json ^
  -o ..\..\projects\SAMPLE\r0\analysis_result.json ^
  --workdir ..\..\projects\SAMPLE\r0\sap ^
  --material Q355B ^
  --column-material Q355B
```

`--material` 选主梁的钢构件材质，`--column-material` 选立柱的，缺省各自用对应截面表里的第一种。

`--across-flats` 选主梁截面的对边距离（141 或 165），缺省 165。同一支架的主梁截面高是同一个值，不分段混用。

## 主梁截面高与壁厚的选法

主梁截面高（对边距离）按产品型号定，不由力学分析结果决定，所以由用户二选一：141 mm 或 165 mm。

选定之后，主梁的**壁厚**由计算结果逐段独立挑选。同一支架上不同段的壁厚可以不同（端部段薄、中间段厚），但截面高是同一个。每段按自己的最大组合内力选最轻的够用壁厚。

在对话里选定的主梁截面高记在 `projects/{项目}/r0/section_selection.json`：

```json
{ "across_flats": "141" }
```

这个文件独立于 `design_case.json`，不改动设计案例的 schema，也不会让设计案例的版本号跳动。

立柱材质在计算前确认。计算之后用户还能在对话里改（比如「立柱材质改成 Q420」），改完已有的结果算作过期，需要重算。

## 截面表

有两张表。主梁和立柱各用一张，材质也分开选。

### 主梁：八角管

有两张表，都是正八角管，壁厚和材质相同，只有对边距离不同：

| 截面表 | 对边距离 |
|---|---:|
| `products/qizhuo30/sections/secton-octagon-165.json` | 165 mm |
| `products/qizhuo30/sections/section-octagon-141.json` | 141 mm |

几何参数（A、I、W、torsion）与材质无关，只由壁厚确定。表里的 `materials` 列出可用的钢材，几何参数由各材质共用；每种材质只有自己的 `fy` 不同。计算时选定一种材质，只用它自己的 fy。

可选材质：`Q355B`、`Q235B`、`S350`、`S420`、`S450`、`S550`。其中 `S350` 不是 EN 10025 的牌号，按项目指定的名义牌号处理，用料前要核对质量证明书。

追加壁厚：

```text
python -m sap2000 sections --from 2.0 --to 4.0 --step 0.1
```

已有的厚度不重算、不改动。几何参数与材质无关，所以追加厚度不用指定材质。给 141 表追加厚度时指明表和对边距离：

```text
python -m sap2000 sections --table ..\..\products\qizhuo30\sections\section-octagon-141.json --across-flats 141 --from 2.0 --to 4.0 --step 0.1
```

`--across-flats` 和表里记的对边距离对不上时命令会报错，不会写坏文件。

### 立柱：W 形工字钢

截面表在 `products/qizhuo30/sections/section-column-w.json`，共 51 个 W6、W8 型号，按重量从小到大排序。

查看表里的截面：

```text
python -m sap2000 column-sections
```

可选材质：`Q235B`、`Q355B`、`Q420`、`Q460`、`A572G R50`、`A572G R65`。`A572G R50` 是 ASTM A572 Gr.50（50 ksi = 345 MPa），`A572G R65` 是 Gr.65（65 ksi = 450 MPa）。

AISC Shapes Database v15.0 里真实存在的只有 10 个型号，其余 41 个是按同系列真实型钢的外形尺寸推算的项目自定型钢，每行的 `rolled` 和 `aisc_source` 标明了来源，用料前必须用实际型钢表替换。

立柱在支架平面内受弯，用弱轴控制，验算取 `W_el_weak_mm3`。
