# mini 连通性 LVS 与互连 RC

[connectivity.py](../pdksdk/connectivity.py) 以读回的器件实例、端子探针和金属矩形为输入。可在同一平面连接任意数量的已知实例。器件型号、参数、引脚名及其物理坐标由调用方从 OA 读取。CT、PO 等器件内部连接应先映射到可访问的金属。体端需要独立指定探针。此模块不会从裸扩散图形识别器件或推导井连接。

## 使用

坐标单位为 µm，矩形依次为左、下、右、上。每个外部网络提供一个名称和一个金属探针，SPICE 端口名限于字母、数字、下划线，保留 `__opdk_` 前缀。下例演示两个端子的电阻及其外接引线。

```python
from pdksdk import connectivity as c

layout = {"M1": [(0, 0, 5, 1), (0, 2, 5, 3)]}
ports = {"src": ("M1", 0, 0.5), "ret": ("M1", 0, 2.5)}
devices = {"R1": dict(model="rpoly", params={"w": 1, "l": 2},
                      pins={"A": ("M1", 5, 0.5), "B": ("M1", 5, 2.5)})}
reference = {"R1": dict(model="rpoly", params={"w": 1, "l": 2},
                        pins={"A": "src", "B": "ret"})}
actual = c.extract(layout, devices, ports)
c.compare(actual, reference)
rc = c.pex(layout, devices, ports)
print(rc["spice"])
print(rc["devices"]["R1"]["pins"])
```

`extract` 计算同层矩形的几何并集。共边长度大于零时连通，仅角点接触时分离。V1 的整个矩形需要在两层金属上均有覆盖。探针必须命中唯一连通分量。DRC 的制造网格、线宽、包围和间距仍需在输入端独立校验。

`compare` 要求实例名、模型、参数及端子集合一致。网络按引脚集合建立双射，内部网络允许改名。外部网络必须保持原名。将提取结果经 JSON 存取后，需要在比对时重新传入 `ports=ports`。调用方应独立核对原理图和版图的顶层端口清单。此实现不识别等效器件并联、源漏互换、层次实例重命名或未接器件的浮空金属。

## RC 回标

`pex` 返回的 `spice` 只含 R、C 元件。使用 `devices` 中的回标引脚网名生成器件行，与 SPICE 片段、模型及激励组合后运行。原始设备网名仅适用于前仿。电阻名称保留 Ropdk 前缀，电容名称保留 Copdk 前缀。

| 项 | 示例假设 |
| --- | --- |
| M1 方阻、对地电容密度 | 2 Ω/□、0.5 fF/µm² |
| M2 方阻、对地电容密度 | 1 Ω/□、0.3 fF/µm² |
| V1 | 每个通孔 1 Ω |
| 同层异网边缘耦合 | 投影相交长度除以侧向净距，再乘 0.05 fF |
| 跨层异网正对耦合 | 重叠面积乘以 0.1 fF/µm² |

金属并集拆分为不重复计面积的矩形。每块沿长轴在探针、中心、通孔和连接边中点切段，按方阻乘以段长与线宽之比计算电阻。方形优先取水平轴。电容集中在每块中心。忽略横向扩展电阻、同网耦合和屏蔽，缺少硅数据校准。r_ohm 表示所有输出电阻之和，端到端等效值需要求解电路。cg_ff 与 cc_ff 分别为输出对地电容和耦合电容之和。

## 验证

```bash
python3 -m unittest discover -s tests -p test_connectivity.py -v
python3 -c 'from pdksdk.connectivity import selftest; print(selftest())'
```

自检基准含两根 5 × 1 的 M1、一个 V1 和一根 7 × 1 的 M2。驱动路径长 4 µm 和 6 µm，邻线探针至集中电容再计 2 µm。电阻之和为 8 + 1 + 6 + 4 = 19 Ω，地电容 7.1 fF，平行边缘与正对耦合合计 0.35 fF。自检要求删除通孔和桥接异网的反例均被拒绝。

单元测试另覆盖平移、分段、重叠、内网改名、错误体连接、模型或尺寸不符以及双通孔链。安装 ngspice 时，会对双通孔链施加 1 mA 直流，串联 1 kΩ 负载，验证 17 Ω 互连的输入电压为 1.017 V。
