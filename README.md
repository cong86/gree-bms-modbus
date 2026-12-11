# Gree BMS Modbus

独立的 Home Assistant 本地集成，通过格力 Gateway Mini 的 Modbus TCP 接口配置和控制多联机内机。与现有 `congmodbus` 集成保持分离。

## 当前功能

- Config Flow：手动网关配置和局域网只读扫描。
- 读取 Word101 与 128 位内机存在位图，自动发现内机。
- 每台内机提供 Climate 和实际风速 Sensor。
- 组件自有 `pymodbus` 客户端，串行访问同一 TCP/RS485 通道。
- 支持重新配置、轮询选项和通信失败后的下一轮重连。

## 开发与验证

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install pytest pytest-asyncio voluptuous pymodbus==3.13.1 ruff
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check custom_components tests
```

`tests/conftest.py` 仅为纯单元测试提供小型 HA API 替身。`tests/ha_abortflow_regression.py` 必须挂载到对应 HA 正式镜像中运行，用于验证真实 `AbortFlow` 行为；它不是生产组件文件。

当前版本 `0.1.2`：保留配置流程的正常中断原因；局域网初筛只对 Word101 做一次只读探测，确认格力网关后再执行带重试的完整发现，避免不存在的 Slave 触发多轮长等待。完整局域网扫描及更多控制项目以知识库验收记录为准，不以单元测试代替真实设备验收。

## 协议资料

Gree GMV Modbus Protocol V2.1（2024-05-29）：Word101、Bit120 起始的 128 位位图，以及每台内机 22 Word 数据块。
