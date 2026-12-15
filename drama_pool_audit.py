"""Private local comparison only. Never registers devices or sends a request."""
import hashlib
import hmac
import json
import os
import secrets
import tempfile
from pathlib import Path

_GROUPS = {
    "选中设备": ("device_id", "install_id", "cdid", "openudid"),
    "注册归属": ("app_id", "origin", "status"),
    "设备档案": ("app_name", "registered_version_code", "version_name",
                 "channel", "device_type", "os_version", "user_agent"),
    "Cookie 字段": ("ttreq", "store_region", "store_region_src"),
}


def report_path(pool_path):
    return Path(pool_path).resolve().with_name(
        Path(pool_path).resolve().name + ".playback-audit.json"
    )


def _digest(key, value):
    data = json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return hmac.new(key, data.encode("ascii"), hashlib.sha256).hexdigest()


def _fingerprints(path, record, key):
    return {
        "设备池路径": _digest(key, os.path.normcase(str(path.resolve()))),
        **{name: _digest(key, [(f, f in record, str(record.get(f) or "")) for f in fields])
           for name, fields in _GROUPS.items()},
    }


class Capture:
    """Opt-in observer for the actual first selected playback record."""
    def __init__(self, path, notify=print):
        self.path = Path(path)
        self.notify = notify
        self.attempted = False

    def __call__(self, record):
        if self.attempted:
            return
        self.attempted = True
        target = report_path(self.path)
        key = secrets.token_bytes(32)
        snapshot = {"version": 1, "comparison_key": key.hex(),
                    "fingerprints": _fingerprints(self.path, record, key)}
        temp = None
        try:
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=target.parent,
                                             prefix=".pool-audit-", delete=False) as f:
                temp = Path(f.name)
                json.dump(snapshot, f, ensure_ascii=True)
            os.replace(temp, target)
        except OSError:
            self.notify("[档案诊断] 无法保存快照，正常下载流程不受影响。")
        else:
            self.notify("[档案诊断] 已记录本次实际选中的取流档案。")
        finally:
            if temp is not None:
                try:
                    temp.unlink(missing_ok=True)
                except OSError:
                    pass


def check(pool_path, pool_cls, snapshot_path=None, notify=print):
    path = Path(pool_path)
    baseline = Path(snapshot_path) if snapshot_path else report_path(path)
    if not path.is_file():
        notify("[档案诊断] 找不到设备池；未创建新设备或文件。")
        return 2
    try:
        with baseline.open(encoding="utf-8") as f:
            raw = f.read(8193)
        if len(raw) > 8192:
            raise ValueError("snapshot too large")
        saved = json.loads(raw)
        key = bytes.fromhex(saved["comparison_key"])
        fingerprints = saved["fingerprints"]
        if (saved["version"] != 1 or len(key) != 32 or not isinstance(fingerprints, dict)
                or set(fingerprints) != {"设备池路径", *_GROUPS}
                or not all(isinstance(v, str) and v.isascii() and len(v) == 64
                           for v in fingerprints.values())):
            raise ValueError("invalid snapshot")
    except FileNotFoundError:
        notify("[档案诊断] 找不到基准；先用 --record-pool-audit 运行原下载命令。")
        return 2
    except (KeyError, TypeError, ValueError, OSError):
        notify("[档案诊断] 基准无法读取或格式无效；未打印文件内容。")
        return 2
    try:
        record = pool_cls(str(path)).peek_playback()
    except (OSError, ValueError, RuntimeError):
        notify("[档案诊断] 无法读取设备池；未打印文件内容。")
        return 2
    if record is None:
        notify("[档案诊断] 池内没有可复用的已注册取流档案；没有发起注册。")
        return 2
    now = _fingerprints(path, record, key)
    same = {name: hmac.compare_digest(value, fingerprints[name]) for name, value in now.items()}
    for name, matches in same.items():
        notify(f"{name}：{'一致' if matches else '不同'}")
    notify("结论：离线档案一致，未验证上游是否接受该会话。"
           if all(same.values()) else "结论：有本地差异，未修改设备池。")
    return 0 if all(same.values()) else 1
