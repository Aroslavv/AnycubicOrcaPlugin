"""OrcaSlicer 2.5+ ResourcePrinterAsset capability bundling Anycubic Kobra bed models and textures."""

from __future__ import annotations

from pathlib import Path

try:
    from orca.resource_printer_asset import ResourcePrinterAssetPluginCapabilityBase
    HAS_NATIVE_PRINTER_ASSET = True
except ImportError:
    HAS_NATIVE_PRINTER_ASSET = False

    class ResourcePrinterAssetPluginCapabilityBase:
        def __init__(self):
            pass


class AnycubicPrinterAssets(ResourcePrinterAssetPluginCapabilityBase):
    """Provides Anycubic Kobra 4 / X / S1 / S1 Max / Kobra 3 buildplate STL models & SVG textures."""

    def __init__(self) -> None:
        super().__init__()
        self._assets_dir = Path(__file__).resolve().parent / "assets"

    def get_name(self) -> str:
        return "Anycubic Bed Assets"

    def get_asset_dir(self) -> str:
        if self._assets_dir.is_dir():
            return str(self._assets_dir)
        return ""
