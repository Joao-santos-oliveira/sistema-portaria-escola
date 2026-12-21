from app.adapters.base import BaseDeviceAdapter
from app.adapters.controlid_adapter import ControlIdStyleAdapter
from app.adapters.generic_webhook import GenericWebhookAdapter
from app.adapters.hikvision_adapter import HikvisionIsapiAdapter
from app.adapters.intelbras_adapter import IntelbrasStyleAdapter

_ADAPTERS: dict[str, BaseDeviceAdapter] = {
    GenericWebhookAdapter.adapter_name: GenericWebhookAdapter(),
    ControlIdStyleAdapter.adapter_name: ControlIdStyleAdapter(),
    IntelbrasStyleAdapter.adapter_name: IntelbrasStyleAdapter(),
    HikvisionIsapiAdapter.adapter_name: HikvisionIsapiAdapter(),
}


def get_device_adapter(adapter_type: str) -> BaseDeviceAdapter:
    adapter = _ADAPTERS.get(adapter_type)
    if not adapter:
        supported = ", ".join(sorted(_ADAPTERS.keys()))
        raise ValueError(
            f"Adaptador '{adapter_type}' não registrado. Suportados: {supported}"
        )
    return adapter


def list_registered_adapters() -> list[dict[str, str]]:
    return [
        {"name": adapter.adapter_name, "description": adapter.description}
        for adapter in _ADAPTERS.values()
    ]
