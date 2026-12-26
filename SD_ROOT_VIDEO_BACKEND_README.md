# HESHAM SD ROOT VIDEO EVIDENCE — BACKEND

The existing authenticated device evidence catalog, begin/chunk/complete media transfer, and remote playback APIs are retained. No PostgreSQL table changes or secret updates are required for this SD-root change. Files remain on the tablet until requested; existing server transfers are transient, not permanent cloud evidence storage.

Deploy the updated TABLET source to a test device. The remote Web UI can only show recorded video after the vendor recorder creates a compatible MP4, the tablet indexes it, publishes the catalog, and the remote user requests the file.

IMPORTANT: Backend max temporary transfer currently 48 MiB per file. Firmware vendor recording or public SD root permissions and the 15+15s exact trimmed segment are not guaranteed in this release.
