# CPU Temperature Monitor

A lightweight, production-quality Python CLI tool for monitoring CPU core temperatures on Linux. Supports continuous polling, multiple output formats, threshold alerting, and automatic sensor backend fallback.

## Installation

```bash
pip install -r requirements.txt
```

## Usage

### One-time temperature read

```bash
./cpu_temp.py -o
```

### Continuous monitoring (default)

```bash
./cpu_temp.py
```

### Custom polling interval (every 2 seconds)

```bash
./cpu_temp.py --interval 2
```

### Limit to 10 readings

```bash
./cpu_temp.py --count 10
```

### Show only a specific core

```bash
./cpu_temp.py -o --cpu 0
```

### Show only the maximum temperature across cores

```bash
./cpu_temp.py -o --max
```

### CSV output (pipeable to a file or spreadsheet)

```bash
./cpu_temp.py --format csv --count 5 > temps.csv
```

### JSON output (machine-parseable)

```bash
./cpu_temp.py -o --format json
```

### Threshold alerting

Warn and exit with code 2 if any core exceeds 80 °C:

```bash
./cpu_temp.py --threshold 80 --count 5
```

## Output Format Examples

### Text (default)

```
[2025-01-15 14:32:01]
  coretemp: 45.2 °C
  coretemp: 47.8 °C
  coretemp: 44.1 °C
  coretemp: 46.3 °C
```

### CSV

```
timestamp,sensor,temperature_c
2025-01-15 14:32:01,coretemp,45.2
2025-01-15 14:32:01,coretemp,47.8
```

### JSON

```json
{
  "timestamp": "2025-01-15 14:32:01",
  "readings": [
    {"sensor": "coretemp", "temperature_c": 45.2},
    {"sensor": "coretemp", "temperature_c": 47.8}
  ]
}
```

## CLI Reference

| Flag              | Short | Default     | Description                                  |
|-------------------|-------|-------------|----------------------------------------------|
| `--cpu INDEX`     | `-c`  | all         | 0-based CPU core index                       |
| `--interval SEC`  | `-i`  | 1.0         | Polling interval in seconds (min: 0.1)       |
| `--count N`       | `-n`  | -1          | Number of readings (-1 = continuous)         |
| `--format FMT`    | `-f`  | text        | Output format: `text`, `csv`, `json`         |
| `--threshold C`   | `-t`  | none        | Warn if temperature exceeds C °C             |
| `--max`           | `-m`  | false       | Show only the maximum temperature            |
| `--onetime`       | `-o`  | false       | Single reading then exit                     |

## Exit Codes

| Code | Meaning                          |
|------|----------------------------------|
| 0    | Success                          |
| 1    | Error (cannot read temperatures) |
| 2    | Threshold exceeded               |

## Fallback Mechanism

The tool attempts to read CPU temperatures using two methods, in order:

1. **psutil** — The primary method calls `psutil.sensors_temperatures()`, which queries kernel thermal data through the `lm-sensors` library. This provides labeled per-core readings with additional metadata (high, critical thresholds).

2. **sysfs thermal zones** — If psutil is unavailable, not compiled with sensor support, or returns no data, the tool falls back to reading from the Linux sysfs interface:
   - First tries `/sys/class/thermal/thermal_zone*/temp`
   - Then tries `/sys/devices/virtual/thermal/thermal_zone*/temp`

Each sysfs temp file contains a raw integer value in millidegrees Celsius, which is divided by 1000 to produce the final reading. The companion `type` file in the same directory is used for sensor labeling.

## Requirements

- **Python 3.7+**
- **Linux** with thermal zone support (most modern kernels expose `/sys/class/thermal/`)
- **psutil** compiled with sensor support (requires `lm-sensors` development headers at build time)
  - If psutil lacks sensor support, the sysfs fallback will be used automatically

## License

MIT
