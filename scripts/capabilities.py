"""能力资产的纯规划与有预算检索，不拥有个人偏好或工程规范的权威。

调用方负责授权、独占锁、项目解析和原子写入；此模块不执行资产描述的
命令或流程。证据引用只做结构检查，真实性、适用性和提升范围仍须人工核验。
"""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import re


KINDS = {"module", "pitfall", "workflow"}
STATUSES = {"candidate", "active", "retired"}
DETAILS = {
    "module": {"reuse_points": list, "interface": str},
    "pitfall": {"triggers": list, "prechecks": list, "recovery": str},
    "workflow": {"steps": list, "acceptance": list},
}


def _text(value: object, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing non-empty text: {name}")


def _identifier(value: object, name: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(
        r"[a-z0-9][a-z0-9-]{0,95}", value
    ):
        raise ValueError(f"Invalid {name}")


def _texts(value: object, name: str, *, allow_empty: bool = False) -> None:
    """空列表和「给错了类型」是两件不同的事：前者是没想好，后者是格式不对。"""
    if not isinstance(value, list):
        tail = " (may be empty: [])" if allow_empty else ""
        raise ValueError(f"{name} must be a list of text{tail}")
    if not value and not allow_empty:
        raise ValueError(f"{name} is empty: give at least one entry")
    for item in value:
        _text(item, name)
    if len(value) != len(set(value)):
        raise ValueError(f"Duplicate {name}")


def _collect(errors: list[str], check) -> None:
    """跑一项检查，出错就记下来：契约有九个字段，不该改一处报一处。"""
    try:
        check()
    except ValueError as exc:
        errors.append(str(exc))


def _add(errors: list[str], message: str) -> None:
    if message not in errors:
        errors.append(message)


def _report(errors: list[str]) -> None:
    if not errors:
        return
    raise ValueError("\n".join(errors))


def _source(value: object) -> None:
    if not isinstance(value, dict):
        raise ValueError("source must be an object")
    for field in ("reference", "quote"):
        _text(value.get(field), f"source.{field}")


def _scope(value: dict, projects: dict | None) -> None:
    if value.get("scope") not in {"global", "project"}:
        raise ValueError("scope must be global or project")
    if value["scope"] == "global":
        if value.get("project_id") is not None:
            raise ValueError("Global asset/use cannot carry project_id")
        return
    _identifier(value.get("project_id"), "project_id")
    if projects is not None and value["project_id"] not in projects:
        raise ValueError("Unknown capability project")


def validate_asset(asset: dict, projects: dict | None = None) -> None:
    """校验资产契约；active 表示可检索的工程资产，不表示用户偏好。

    一次把该说的都说清：`asset-save` 的契约有九个必填字段，改一处报一处，
    人就得来回交八趟才知道自己到底要写什么；缺的字段名一次给全，改一遍就够。
    """
    if not isinstance(asset, dict) or asset.get("kind") not in KINDS:
        raise ValueError(
            "Unknown capability kind: use " + " / ".join(sorted(KINDS))
        )
    errors: list[str] = []
    _collect(errors, lambda: _identifier(asset.get("id"), "asset.id"))
    _collect(errors, lambda: _scope(asset, projects))
    if asset.get("status") not in STATUSES:
        _add(
            errors,
            "Invalid capability status: use " + " / ".join(sorted(STATUSES)),
        )
    for field in ("statement", "authoritative_ref"):
        _collect(errors, lambda field=field: _text(asset.get(field), field))
    for field in ("conditions", "exclusions", "keywords"):
        _collect(errors, lambda field=field: _texts(asset.get(field), field))
    _collect(errors, lambda: _source(asset.get("source")))
    evidence = asset.get("evidence")
    _collect(errors, lambda: _texts(evidence, "evidence", allow_empty=True))
    if asset.get("status") == "active" and isinstance(evidence, list) and not evidence:
        _add(errors, "Active capability requires evidence")
    details = asset.get("details")
    if not isinstance(details, dict):
        _add(errors, "details must be an object")
    else:
        for field, field_type in DETAILS[asset["kind"]].items():
            if field_type is list:
                _collect(
                    errors,
                    lambda field=field: _texts(details.get(field), f"details.{field}"),
                )
            else:
                _collect(
                    errors,
                    lambda field=field: _text(details.get(field), f"details.{field}"),
                )
    _report(errors)


def empty_catalog() -> dict:
    return {"schema_version": 1, "revision": 0, "assets": [], "history": [], "uses": []}


def _asset_map(catalog: dict) -> dict:
    return {asset["id"]: asset for asset in catalog["assets"]}


def validate_use(usage: dict, catalog: dict, projects: dict | None = None) -> None:
    """历史使用可指向现已退役资产；新使用的有效状态在规划时检查。"""
    if not isinstance(usage, dict):
        raise ValueError("Capability use must be an object")
    errors: list[str] = []
    _collect(errors, lambda: _identifier(usage.get("id"), "use.id"))
    _collect(errors, lambda: _scope(usage, projects))
    _collect(errors, lambda: _source(usage.get("source")))
    result = usage.get("result")
    if result not in {"unknown", "verified", "corrected"}:
        _add(errors, "Invalid capability result: use unknown / verified / corrected")
    evidence = usage.get("evidence")
    _collect(errors, lambda: _texts(evidence, "evidence", allow_empty=True))
    if result in {"verified", "corrected"} and not (
        isinstance(evidence, list) and evidence
    ):
        _add(errors, "Verified/corrected use requires evidence")
    assets = _asset_map(catalog)
    for field in ("retrieved_asset_ids", "used_asset_ids"):
        ids = usage.get(field)
        _collect(errors, lambda field=field, ids=ids: _texts(ids, field, allow_empty=True))
        if not isinstance(ids, list):
            continue
        for asset_id in ids:
            if asset_id not in assets:
                _add(errors, f"{field} refers to unknown asset: {asset_id}")
                continue
            asset = assets[asset_id]
            if asset["scope"] == "project" and (
                usage.get("scope") != "project"
                or asset["project_id"] != usage.get("project_id")
            ):
                _add(errors, f"{field} crosses project scope: {asset_id}")
    _report(errors)


def validate_catalog(catalog: dict, projects: dict | None = None) -> None:
    if not isinstance(catalog, dict) or catalog.get("schema_version") != 1:
        raise ValueError("Unsupported capability schema; preserve data")
    if type(catalog.get("revision")) is not int or catalog["revision"] < 0:
        raise ValueError("Invalid capability revision")
    for field in ("assets", "history", "uses"):
        if not isinstance(catalog.get(field), list):
            raise ValueError(f"Capability {field} must be a list")
    for asset in catalog["assets"]:
        validate_asset(asset, projects)
    ids = [asset["id"] for asset in catalog["assets"]]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate capability ID")
    for entry in catalog["history"]:
        if not isinstance(entry, dict):
            raise ValueError("Invalid capability history")
        validate_asset(entry.get("asset"), projects)
        _text(entry.get("recorded_at"), "history.recorded_at")
        if entry["asset"]["id"] not in ids:
            raise ValueError("Orphan capability history")
    use_ids = []
    for usage in catalog["uses"]:
        validate_use(usage, catalog, projects)
        use_ids.append(usage["id"])
    if len(use_ids) != len(set(use_ids)):
        raise ValueError("Duplicate capability use ID")


def load_catalog(root: Path, projects: dict | None = None) -> dict:
    """未安装资产库兼容为空；已存在的损坏文件必须报错，禁止重置。"""
    path = root / "data/capabilities.json"
    if not path.exists():
        return empty_catalog()
    try:
        catalog = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as error:
        # 这个文件里是手写的资产，坏了不能悄悄重建：说清是哪个文件、第几行。
        raise ValueError(
            f"资产库文件读不懂：{path} 第 {error.lineno} 行第 {error.colno} 列附近——"
            "尾逗号、单引号、注释这些 JSON 都不认。先备份这份文件再改，"
            "它不会自动重建，里面的资产删了就没了。"
        ) from error
    except UnicodeDecodeError as error:
        raise ValueError(
            f"资产库文件不是 UTF-8：{path}。另存成 UTF-8 再跑。"
        ) from error
    validate_catalog(catalog, projects)
    return catalog


def _check_revision(catalog: dict, expected_revision: int) -> None:
    """对不上就把两个数摆出来，并说清这是资产库自己的计数器。

    跟规则库撞 revision 的处理一样：说哪一步该做什么，别只回一句 reload。
    """
    actual = catalog["revision"]
    if type(expected_revision) is not int or expected_revision != actual:
        raise ValueError(
            f"资产库已经改过：现在是 rev {actual}，这次带的是 {expected_revision}。"
            "\n  它是资产库自己的计数器，不是规则库的 revision。"
            "\n  下一步：跑 intent assets，读输出里的 revision，再存一次；"
            "或省掉 --expected-revision，它自己取当前值。"
        )


def upsert_plan(
    catalog: dict,
    asset: dict,
    projects: dict,
    expected_revision: int,
    recorded_at: str,
) -> dict:
    """纯规划：同 ID 的修改保存旧版本，范围扩大必须另建资产并核验证据。"""
    validate_catalog(catalog, projects)
    _check_revision(catalog, expected_revision)
    validate_asset(asset, projects)
    _text(recorded_at, "recorded_at")
    result = deepcopy(catalog)
    existing = _asset_map(catalog).get(asset["id"])
    replacement = deepcopy(asset)
    replacement.pop("recorded_at", None)
    if existing is not None:
        identity = ("kind", "scope", "project_id")
        if any(existing.get(field) != asset.get(field) for field in identity):
            raise ValueError(
                "Capability identity/scope change requires a separate asset"
            )
        previous = {
            key: value for key, value in existing.items() if key != "recorded_at"
        }
        if previous == replacement:
            return result
        result["history"].append(
            {"asset": deepcopy(existing), "recorded_at": recorded_at}
        )
        index = next(
            index
            for index, item in enumerate(result["assets"])
            if item["id"] == asset["id"]
        )
        result["assets"][index] = {**replacement, "recorded_at": recorded_at}
    else:
        result["assets"].append({**replacement, "recorded_at": recorded_at})
    result["revision"] += 1
    validate_catalog(result, projects)
    return result


def _terms(value: str) -> set[str]:
    words = set(re.findall(r"[a-z0-9_-]+", value.lower()))
    for segment in re.findall(r"[\u3400-\u9fff]+", value):
        if len(segment) == 1:
            words.add(segment)
        words.update(segment[index : index + 2] for index in range(len(segment) - 1))
    return words


def select_assets(
    catalog: dict,
    query: str,
    project_id: str | None = None,
    limit: int = 3,
    budget: int = 3000,
    include_candidates: bool = False,
) -> dict:
    """透明词匹配；完整卡片不截断，超预算延后并告知调用方。"""
    validate_catalog(catalog)
    if type(limit) is not int or limit < 1 or type(budget) is not int or budget < 1:
        raise ValueError("Capability limit and budget must be positive integers")
    query_terms = _terms(query)
    matches = []
    statuses = {"active", "candidate"} if include_candidates else {"active"}
    for asset in catalog["assets"]:
        if asset["status"] not in statuses:
            continue
        if asset["scope"] == "project" and asset["project_id"] != project_id:
            continue
        searchable = " ".join(
            [asset["statement"], *asset["keywords"], *asset["conditions"]]
        )
        score = len(query_terms & _terms(searchable))
        if query_terms and score == 0:
            continue
        matches.append((score, asset))
    matches.sort(key=lambda match: (-match[0], match[1]["id"]))
    cards = []
    chars = 0
    for score, asset in matches:
        # 原话只在展开时读取；条件、例外和类型专属检查始终随卡片携带。
        card = {
            key: deepcopy(value)
            for key, value in asset.items()
            if key not in {"source", "recorded_at"}
        }
        card["source_reference"] = asset["source"]["reference"]
        cost = len(json.dumps(card, ensure_ascii=False))
        if len(cards) < limit and chars + cost <= budget:
            cards.append(card)
            chars += cost
    deferred = len(matches) - len(cards)
    return {
        "revision": catalog["revision"],
        "assets": cards,
        "matched_count": len(matches),
        "deferred_count": deferred,
        "needs_expansion": deferred > 0,
        "context_chars": chars,
        "budget_chars": budget,
        "includes_candidates": include_candidates,
    }


def record_use_plan(
    catalog: dict,
    usage: dict,
    projects: dict,
    expected_revision: int,
    recorded_at: str,
) -> dict:
    """纯规划：使用记录追加且可重试；重复 ID 的内容差异不可覆盖历史。"""
    validate_catalog(catalog, projects)
    _check_revision(catalog, expected_revision)
    validate_use(usage, catalog, projects)
    _text(recorded_at, "recorded_at")
    result = deepcopy(catalog)
    payload = {
        key: deepcopy(value) for key, value in usage.items() if key != "recorded_at"
    }
    existing = next(
        (item for item in catalog["uses"] if item["id"] == usage["id"]), None
    )
    if existing:
        prior = {key: value for key, value in existing.items() if key != "recorded_at"}
        if prior != payload:
            raise ValueError("Capability use ID already has different content")
        return result
    assets = _asset_map(catalog)
    for asset_id in usage["used_asset_ids"]:
        if assets[asset_id]["status"] != "active":
            raise ValueError("Only active capabilities can be recorded as used")
    result["uses"].append({**payload, "recorded_at": recorded_at})
    result["revision"] += 1
    validate_catalog(result, projects)
    return result
