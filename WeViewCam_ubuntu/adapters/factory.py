# -*- coding: utf-8 -*-
"""Adapter Factory (lazy imports: vendor SDK modules load only when a
device of that brand is actually used, keeping startup/import light)."""
from core.base_adapter import BaseDeviceAdapter, DeviceInfo, ProtocolType
from core.logger import get_logger

logger = get_logger("AdapterFactory")


def create_device_adapter(device_info: DeviceInfo) -> BaseDeviceAdapter:
    proto = device_info.protocol
    p = proto.value if isinstance(proto, ProtocolType) else str(proto)
    if p == "dahua":
        from adapters.dahua.adapter import DahuaAdapter
        return DahuaAdapter(device_info)
    if p in ("onvif", "custom_rtsp"):
        from adapters.onvif.adapter import OnvifAdapter
        return OnvifAdapter(device_info)
    if p == "gb28181":
        from adapters.gb28181.adapter import GB28181Adapter
        return GB28181Adapter(device_info)
    if p == "uniview":
        from adapters.uniview.adapter import UniviewAdapter
        return UniviewAdapter(device_info)
    if p == "tiandy":
        from adapters.tiandy.adapter import TiandyAdapter
        return TiandyAdapter(device_info)
    if p != "hikvision":
        logger.warning(f"未知或未指定协议 '{proto}', 默认使用海康威视适配器")
    from adapters.hikvision.adapter import HikvisionAdapter
    return HikvisionAdapter(device_info)
