from datetime import datetime
from ftplib import error_perm

from dwarf_alpaca.dwarf import ftp_client
from dwarf_alpaca.dwarf.ftp_client import DwarfFtpClient, FtpPhotoEntry


def test_astro_directory_sort_key_handles_v3_timestamp_formats():
    standard = "DWARF_RAW_TELE_M11_EXP_1_GAIN_60_2026-08-08-21-41-38-905"
    compact = "DWARF_RAW_WIDE_M31_20260713-072542679"
    older = "DWARF_RAW_TELE_M42_EXP_15_GAIN_60_2025-10-13-19-24-18-462"

    assert DwarfFtpClient._astro_directory_sort_key(standard) == 20260808214138905
    assert DwarfFtpClient._astro_directory_sort_key(compact) == 20260713072542679
    assert DwarfFtpClient._astro_directory_sort_key(standard) > (
        DwarfFtpClient._astro_directory_sort_key(older)
    )


def test_astro_directory_sort_key_keeps_unknown_names_last():
    assert DwarfFtpClient._astro_directory_sort_key("CALI_FRAME") == 0


def test_embedded_capture_timestamp_prefers_frame_time_over_directory_time():
    path = (
        "/Astronomy/DWARF_RAW_TELE_EXP_15_GAIN_60_2026-08-26-12-44-02-379/"
        "15s60_VIS_20260826-124422893_45C.fits"
    )

    timestamp = DwarfFtpClient._embedded_capture_timestamp(path)

    assert timestamp == datetime(2026, 8, 26, 12, 44, 22, 893000).timestamp()


def test_current_capture_rejects_stale_path_when_mdtm_is_fresh():
    requested_at = datetime(2026, 8, 26, 12, 56, 0).timestamp()
    entry = FtpPhotoEntry(
        directory="/Astronomy/old",
        name="stacked-16_15s60_VIS_20260826-124408676.fits",
        timestamp=requested_at + 5,
        path=(
            "/Astronomy/DWARF_RAW_TELE_EXP_15_GAIN_60_2026-08-26-12-44-02-379/"
            "stacked-16_15s60_VIS_20260826-124408676.fits"
        ),
    )

    assert not DwarfFtpClient._is_current_capture(entry, requested_at)


def test_current_capture_accepts_recent_embedded_frame_time():
    requested_at = datetime(2026, 8, 26, 12, 44, 20).timestamp()
    entry = FtpPhotoEntry(
        directory="/Astronomy/new",
        name="15s60_VIS_20260826-124422893_45C.fits",
        timestamp=requested_at,
        path="/Astronomy/new/15s60_VIS_20260826-124422893_45C.fits",
    )

    assert DwarfFtpClient._is_current_capture(entry, requested_at)


def test_future_astro_folder_cannot_hide_current_capture(monkeypatch):
    root = "/Astronomy"
    current = f"{root}/DWARF_RAW_TELE_EXP_10_GAIN_90_2026-12-04-08-20-10-920"
    future = f"{root}/DWARF_RAW_TELE_Sun_EXP_1_GAIN_0_2038-01-01-00-24-31-037"
    frame = "10s90_VIS_20261204-082029657_26C.fits"
    future_frame = "Sun_1s0_Astro_20380101-002435851_32C.fits"
    listing = {
        "/": [],
        root: [future.rsplit("/", 1)[-1], current.rsplit("/", 1)[-1]],
        future: [future_frame],
        current: [frame, future_frame],
    }

    class FakeFtp:
        directory = "/"

        def pwd(self):
            return self.directory

        def cwd(self, directory):
            if directory not in listing:
                raise error_perm(directory)
            self.directory = directory

        def nlst(self):
            return listing[self.directory]

    now = datetime(2026, 12, 4, 8, 20, 33).timestamp()
    monkeypatch.setattr(ftp_client.time, "time", lambda: now)
    ftp = DwarfFtpClient("test", max_astro_directories_per_scan=1)

    assert [entry.path for entry in ftp._collect_astro_entries(FakeFtp())] == [
        f"{current}/{frame}",
    ]
    assert not ftp._is_current_capture(
        FtpPhotoEntry(future, future_frame, now, f"{future}/{future_frame}"), now - 20
    )


def test_astro_lookup_skips_closed_session_with_newer_frame(monkeypatch):
    root = "/Astronomy"
    closed = "Draco_RAW_TELE_EXP_1_GAIN_0_2026-12-04-09-31-22-289"
    current = "Draco_RAW_TELE_EXP_1_GAIN_0_2026-12-04-09-32-01-000"
    closed_frame = "1s0_dark_20261204-093210574_5C.fits"
    current_frame = "1s0_dark_20261204-093206459_5C.fits"
    listings = {
        root: [closed, current],
        f"{root}/{closed}": [closed_frame],
        f"{root}/{current}": [current_frame],
        "/": [],
    }

    class FakeFtp:
        directory = "/"

        def pwd(self):
            return self.directory

        def cwd(self, directory):
            if directory not in listings:
                raise error_perm(directory)
            self.directory = directory

        def nlst(self):
            return listings[self.directory]

    monkeypatch.setattr(ftp_client.time, "time", lambda: datetime(2026, 12, 4, 9, 32, 12).timestamp())
    monkeypatch.setattr(DwarfFtpClient, "_with_connection", lambda self, operation: operation(FakeFtp()))
    ftp = DwarfFtpClient("test")

    latest = ftp._get_latest_photo_entry_sync("TELE", "astro", f"{root}/{closed}")

    assert latest is not None
    assert latest.path == f"{root}/{current}/{current_frame}"
