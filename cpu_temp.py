#!/usr/bin/env python3
"""
cpu_temp.py — CPU temperature monitoring CLI tool.

Reads CPU core temperatures from the system and displays them
in various output formats. Supports continuous monitoring,
threshold alerting, and multiple output formats.

Uses psutil as the primary sensor backend, with automatic
fallback to Linux sysfs thermal zones when psutil cannot
provide temperature data.
"""

import argparse
import csv
import io
import json
import sys
import time
from typing import Any, Dict, List, Optional, Tuple


try:
    import psutil
except ImportError:
    psutil = None  # type: ignore


# ── Sensor reading ───────────────────────────────────────────────

def _read_psutil_temps() -> Optional[Dict[str, List[Dict[str, Any]]]]:
    """Read temperatures via psutil.sensors_temperatures().

    Returns a nested dict like:
        {
            "coretemp": [
                {"current": 45.0, "high": 87.0, "critical": 100.0},
                {"current": 47.0, "high": 87.0, "critical": 100.0},
                ...
            ],
            ...
        }
    or None if the call fails or returns empty data.
    """
    if psutil is None:
        return None

    try:
        raw = psutil.sensors_temperatures()
    except Exception:
        return None

    # psutil returns None when sensor support is not available
    if not raw:
        return None

    # psutil.sensors_temperatures() returns shwtemp namedtuples
    # (namedtuple subclass), not plain dicts. Normalize them to dicts
    # so downstream code can use .get() consistently.
    result: Dict[str, List[Dict[str, Any]]] = {}
    for name, sensors in raw.items():
        result[name] = []
        for sensor in sensors:
            result[name].append({
                "current": sensor.current,
                "high": sensor.high,
                "critical": sensor.critical,
                "label": sensor.label,
            })

    return result


def _read_sysfs_temps(primary_paths: List[str],
                      fallback_paths: List[str]) -> Optional[Dict[str, List[Dict[str, Any]]]]:
    """Read temperatures from Linux sysfs thermal zones.

    Tries ``primary_paths`` first, then ``fallback_paths``.
    Each path glob resolves to files like
    ``/sys/class/thermal/thermal_zone0/temp`` containing an
    integer millidegree reading.

    Returns a dict keyed by zone name, or None if nothing is readable.
    """
    import glob as globmod

    all_paths = primary_paths + fallback_paths
    zone_files: List[str] = []

    for pattern in all_paths:
        zone_files.extend(sorted(globmod.glob(pattern)))

    if not zone_files:
        return None

    result: Dict[str, List[Dict[str, float]]] = {}
    zones: Dict[str, List[Dict[str, float]]] = {}

    for zone_file in zone_files:
        try:
            with open(zone_file, "r") as fh:
                raw = fh.read().strip()
            temp_c = int(raw) / 1000.0
        except (OSError, ValueError):
            continue

        # Derive a human-friendly label from the zone type
        type_path = zone_file.replace("/temp", "/type")
        temp_label = "unknown"
        try:
            with open(type_path, "r") as fh:
                temp_label = fh.read().strip()
        except OSError:
            pass

        # Also read the tz name from the symlink or directory
        zone_name = zone_file.split("/")[-2]  # e.g. "thermal_zone0"

        # Group x86_PKG_TEMP and similar under "cpu"
        if temp_label.lower() in ("x86_pkg_temp", "cpu", "cpu_thermal",
                                   "cpu_package", "soc_thermal"):
            group = "cpu"
        else:
            group = temp_label

        zones.setdefault(group, [])
        zones[group].append({
            "current": temp_c,
            "label": zone_name,
        })

    if zones:
        return zones

    return None


def get_sysfs_temps() -> Optional[Dict[str, List[Dict[str, Any]]]]:
    """Public wrapper that tries both sysfs thermal-zone paths."""
    primary = ["/sys/class/thermal/thermal_zone*/temp"]
    fallback = ["/sys/devices/virtual/thermal/thermal_zone*/temp"]
    return _read_sysfs_temps(primary, fallback)


def read_temperatures() -> Optional[Dict[str, List[Dict[str, Any]]]]:
    """Read CPU temperatures, using psutil first, then sysfs fallback.

    Returns a unified dict structure regardless of backend.
    Returns None when no backend could supply data.
    """
    # Try psutil first
    temps = _read_psutil_temps()
    if temps is not None:
        return temps

    # Fallback to sysfs
    sysfs_temps = get_sysfs_temps()
    if sysfs_temps is not None:
        return sysfs_temps

    return None


def extract_core_temps(
    raw: Dict[str, List[Dict[str, Any]]],
    core_index: Optional[int],
    max_only: bool,
) -> List[Tuple[str, float]]:
    """Extract the relevant (label, temp) pairs from raw sensor data.

    Args:
        raw:      The raw dict returned by ``read_temperatures()``.
        core_index: If not None, only return the core at this 0-based index.
        max_only:  If True, return only the highest temperature reading.

    Returns:
        A list of (label, temperature) tuples.
    """
    entries: List[Tuple[str, float]] = []

    for sensor_name, sensors in raw.items():
        for sensor in sensors:
            current = sensor.get("current")
            if current is None:
                continue
            label = sensor.get("label", sensor_name)
            entries.append((label, current))

    if core_index is not None and 0 <= core_index < len(entries):
        entries = [entries[core_index]]
    elif core_index is not None:
        print(
            f"Warning: core index {core_index} out of range "
            f"(available: 0-{len(entries) - 1})",
            file=sys.stderr,
        )

    if max_only and entries:
        entries = [(max(entries, key=lambda x: x[1])[0],
                    max(entries, key=lambda x: x[1])[1])]

    return entries


# ── Output formatting ────────────────────────────────────────────

def format_text(entries: List[Tuple[str, float]],
                timestamp: float) -> str:
    """Format readings as human-readable text."""
    ts_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(timestamp))
    lines = [f"[{ts_str}]"]
    for label, temp in entries:
        lines.append(f"  {label}: {temp:.1f} °C")
    return "\n".join(lines)


def format_csv_output(entries: List[Tuple[str, float]],
                      timestamp: float) -> str:
    """Format readings as CSV with header on first call."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["timestamp", "sensor", "temperature_c"])
    ts_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(timestamp))
    for label, temp in entries:
        writer.writerow([ts_str, label, f"{temp:.1f}"])
    return buf.getvalue().rstrip()


def format_json(entries: List[Tuple[str, float]],
                timestamp: float) -> str:
    """Format readings as a JSON object."""
    ts_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(timestamp))
    data = {
        "timestamp": ts_str,
        "readings": [
            {"sensor": label, "temperature_c": round(temp, 1)}
            for label, temp in entries
        ],
    }
    return json.dumps(data, indent=2)


# ── CLI ──────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    """Build and return the argument parser."""
    parser = argparse.ArgumentParser(
        prog="cpu_temp",
        description="Monitor CPU core temperatures in real-time.",
    )
    parser.add_argument(
        "-c", "--cpu",
        type=int,
        default=None,
        metavar="INDEX",
        help="Show only the CPU core at this 0-based index (default: all cores)",
    )
    parser.add_argument(
        "-i", "--interval",
        type=float,
        default=1.0,
        metavar="SECONDS",
        help="Polling interval in seconds, minimum 0.1 (default: 1)",
    )
    parser.add_argument(
        "-n", "--count",
        type=int,
        default=-1,
        metavar="N",
        help="Number of readings to take; -1 for continuous (default: -1)",
    )
    parser.add_argument(
        "-f", "--format",
        choices=["text", "csv", "json"],
        default="text",
        dest="output_format",
        help="Output format (default: text)",
    )
    parser.add_argument(
        "-t", "--threshold",
        type=float,
        default=None,
        metavar="Celsius",
        help="Warning threshold in °C — exits with code 2 if exceeded",
    )
    parser.add_argument(
        "-m", "--max",
        action="store_true",
        default=False,
        help="Show only the maximum temperature across all cores",
    )
    parser.add_argument(
        "-o", "--onetime",
        action="store_true",
        default=False,
        help="Take a single reading and exit (shorthand for --count 1)",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    """Entry point. Returns exit code 0/1/2."""
    parser = build_parser()
    args = parser.parse_args(argv)

    # Validate interval
    if args.interval < 0.1:
        print("Error: --interval must be at least 0.1 seconds.", file=sys.stderr)
        return 1

    # --onetime overrides --count
    if args.onetime:
        args.count = 1

    # CSV: print header only once
    csv_header_printed = False

    try:
        iteration = 0
        threshold_breached = False

        while True:
            # Respect count limit
            if args.count != -1 and iteration >= args.count:
                break

            # Read temperatures
            raw = read_temperatures()
            if raw is None:
                print(
                    "Error: Unable to read CPU temperatures. "
                    "Ensure you are running on Linux with thermal zones, "
                    "or that psutil was compiled with sensor support.",
                    file=sys.stderr,
                )
                return 1

            entries = extract_core_temps(raw, args.cpu, args.max)

            if not entries:
                print("Error: No temperature readings available.", file=sys.stderr)
                return 1

            timestamp = time.time()

            # Format output
            if args.output_format == "text":
                output = format_text(entries, timestamp)
            elif args.output_format == "csv":
                if not csv_header_printed:
                    output = format_csv_output(entries, timestamp)
                    csv_header_printed = True
                else:
                    buf = io.StringIO()
                    writer = csv.writer(buf)
                    ts_str = time.strftime(
                        "%Y-%m-%d %H:%M:%S", time.localtime(timestamp)
                    )
                    for label, temp in entries:
                        writer.writerow([ts_str, label, f"{temp:.1f}"])
                    output = buf.getvalue().rstrip()
            elif args.output_format == "json":
                output = format_json(entries, timestamp)
            else:
                output = format_text(entries, timestamp)

            print(output)

            # Threshold check
            if args.threshold is not None:
                for _label, temp in entries:
                    if temp > args.threshold:
                        print(
                            f"WARNING: Temperature {temp:.1f} °C "
                            f"exceeds threshold {args.threshold:.1f} °C",
                            file=sys.stderr,
                        )
                        threshold_breached = True

            iteration += 1

            # Wait for next cycle (skip if we're done)
            if args.count != -1 and iteration >= args.count:
                break

            time.sleep(args.interval)

        return 2 if threshold_breached else 0

    except KeyboardInterrupt:
        # Graceful exit on Ctrl+C — no traceback
        return 0


if __name__ == "__main__":
    sys.exit(main())
