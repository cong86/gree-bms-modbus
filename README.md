# Gree BMS Modbus

独立的 Home Assistant 本地集成，通过格力 Gateway Mini 的 Modbus TCP 接口发现、配置和控制多联机内机。与现有 `congmodbus` 集成保持分离，可保留旧组件作为回滚方案。

## 功能

- UI 配置流程：支持手动输入网关和局域网只读扫描。
- 自动发现网关 Slave 地址，并读取 128 位内机存在位图发现内机。
- 每台内机提供 Climate 实体和实际风速 Sensor。
- 支持开关、模式、温度和风速控制；温度步进为 1 ℃。
- 组件自有串行 `pymodbus` 客户端，避免同一 TCP/RS485 通道并发访问。
- 支持重新配置、轮询间隔选项和通信失败后的自动重连。
- 提供独立轮询开关、轮询状态和通信状态。
- 控制命令采用 pending 状态保护，避免轮询旧值造成界面回跳。
- 包含旧组件风格的品牌图标。

## 安装

1. 将 `custom_components/gree_bms` 复制到 Home Assistant 的 `config/custom_components/` 目录。
2. 重启 Home Assistant。
3. 进入“设置 → 设备与服务 → 添加集成”，搜索 **Gree BMS Modbus**。
4. 选择局域网扫描，或手动输入网关地址、端口和 Slave 地址，然后选择需要添加的内机。

> 如果同时保留旧 `congmodbus` 组件，请关闭旧组件的主动轮询和原生保活，避免两个组件同时访问同一 TCP/RS485 通道。

## 验证状态

当前版本：`0.1.7`。

本版修复了控制失败后的预期状态残留、局部回读误报全局恢复、旧轮询覆盖新回读三个问题。多台内机发生通信错误后，需完整轮询成功才解除告警。手动暂停期间可重新启用轮询确认恢复。

此前版本已在 Home Assistant `2026.12.2` 和实际格力网关上验证五台内机的开关、模式、温度、风速、独立轮询开关和火凤凰联动。完整局域网扫描、物理断线自愈和长时间运行仍应结合实际设备继续验收，不能以单元测试代替实机结果。

## 开发与验证

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install pytest pytest-asyncio voluptuous pymodbus==3.13.1 ruff
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check custom_components tests
```

`tests/conftest.py` 仅为纯单元测试提供小型 HA API 替身。`tests/ha_abortflow_regression.py` 必须挂载到对应 HA 正式镜像中运行，用于验证真实 `AbortFlow` 行为；它不是生产组件文件。

## 协议资料

Gree GMV Modbus Protocol V2.1（2024-05-29）：Word101、Bit120 起始的 128 位位图，以及每台内机 22 Word 数据块。
