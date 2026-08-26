#!/usr/bin/env python3
"""
家办研究调度器 — Family Office Research Scheduler

管理并发研究线程池。配合 Codex 线程系统使用。

用法:
  python3 scheduler.py status              查看全局状态
  python3 scheduler.py launch              认领一个任务 + 返回线程模板
  python3 scheduler.py assign <ID>         指定认领某个家办
  python3 scheduler.py complete <ID>       标记任务完成
  python3 scheduler.py release <ID>        释放卡住的任务
  python3 scheduler.py reclaim             回收超时的 in_progress 任务
  python3 scheduler.py history             查看历史记录

配置:
  MAX_CONCURRENCY = 5  (可修改)
  LOCK_TIMEOUT = 30 分钟
"""

import json, sqlite3, sys, os, subprocess
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "family_offices.db")
STATE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".scheduler_state.json")
MAX_CONCURRENCY = 5
LOCK_TIMEOUT_MINUTES = 30

# ── 辅助 ────────────────────────────────────────────────────

def load_state():
    """加载调度器状态"""
    if os.path.exists(STATE_PATH):
        try:
            with open(STATE_PATH) as f:
                return json.load(f)
        except:
            pass
    return {"pool_size": MAX_CONCURRENCY, "threads": [], "history": []}

def save_state(state):
    with open(STATE_PATH, "w") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    return conn

def sanitize_filename(name):
    safe = "".join(c if c.isalnum() or c in ("-","_",".") else "_" for c in str(name))
    while "__" in safe: safe = safe.replace("__","_")
    return safe.strip("_")

def db_in_progress_count():
    db = get_db()
    try:
        cur = db.execute("SELECT COUNT(*) FROM family_offices WHERE 研究状态 = 'in_progress'")
        return cur.fetchone()[0]
    finally:
        db.close()

def db_stuck_count():
    db = get_db()
    try:
        cur = db.execute("""
            SELECT COUNT(*) FROM family_offices
            WHERE 研究状态 = 'in_progress'
              AND 正在处理 IS NOT NULL
              AND 正在处理 < datetime('now', '-{} minutes', 'localtime')
        """.format(LOCK_TIMEOUT_MINUTES))
        return cur.fetchone()[0]
    finally:
        db.close()

# ── 指令 ────────────────────────────────────────────────────

def cmd_status():
    """全局状态"""
    db = get_db()
    dist = {}
    in_progress = []
    try:
        cur = db.execute("SELECT 研究状态, COUNT(*) AS count FROM family_offices GROUP BY 研究状态")
        for r in cur.fetchall():
            dist[r["研究状态"]] = r["count"]

        cur = db.execute("""
            SELECT ID, 机构名称, "国家/地区", 正在处理
            FROM family_offices WHERE 研究状态 = 'in_progress'
            ORDER BY 正在处理 DESC
        """)
        # 检查每个任务是否超时
        for r in cur.fetchall():
            row = dict(r)
            ts = row.get("正在处理")
            if ts:
                try:
                    dt = datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")
                    elapsed = (datetime.now() - dt).total_seconds() / 60
                    row["运行时长(分钟)"] = round(elapsed, 1)
                    row["超时"] = elapsed > LOCK_TIMEOUT_MINUTES
                except:
                    row["超时"] = False
            else:
                row["超时"] = False
            in_progress.append(row)
    finally:
        db.close()

    state = load_state()
    active = [t for t in state["threads"] if t["status"] in ("active","under_review")]
    pending = [t for t in state["threads"] if t["status"] == "ready"]

    total = sum(dist.values())
    ip = dist.get("in_progress", 0)
    stuck = db_stuck_count()

    result = {
        "数据库": {
            "总数": total,
            "pending": dist.get("pending", 0),
            "in_progress": ip,
            "completed": dist.get("completed", 0),
            "超时(可回收)": stuck,
        },
        "调度器": {
            "池大小": MAX_CONCURRENCY,
            "线程已分配(ready)": len(pending),
            "线程活跃中": len(active),
            "并发余量": max(0, MAX_CONCURRENCY - max(ip - stuck, 0) - len(active)),
            "提示": "运行 scheduler.py reclaim 回收超时任务后可释放额度"
        },
        "进行中": in_progress,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))

def cmd_launch():
    """认领一个任务并输出线程启动模板"""
    state = load_state()
    ip = db_in_progress_count()
    stuck = db_stuck_count()
    state_active = len([t for t in state["threads"] if t["status"] in ("active","under_review")])

    total_active = max(ip - stuck, 0) + state_active

    if total_active >= MAX_CONCURRENCY:
        print(json.dumps({
            "status": "blocked",
            "message": f"并发池已满 ({total_active}/{MAX_CONCURRENCY})",
            "提示": "等待现有线程完成，或运行 scheduler.py reclaim 回收超时任务"
        }, ensure_ascii=False, indent=2))
        return

    # 通过 researcher.py 认领
    result = subprocess.run(
        [sys.executable, "researcher.py", "claim"],
        capture_output=True, text=True, cwd=os.path.dirname(DB_PATH)
    )
    try:
        task = json.loads(result.stdout)
    except:
        print(json.dumps({"status":"error","raw":result.stdout[:500]}, ensure_ascii=False, indent=2))
        return

    if task.get("status") == "error":
        print(json.dumps(task, ensure_ascii=False, indent=2))
        return

    name = task.get("机构名称") or task.get("原始机构名称") or "未知"
    task_id = task.get("ID", "?")
    filename = task.get("_report_filename", f"{task_id}_{sanitize_filename(name)}_深度研究.md")

    print(json.dumps({
        "status": "ready",
        "task_id": task_id,
        "机构名称": name,
        "国家/地区": task.get("国家/地区",""),
        "AUM/资产规模": task.get("AUM/资产规模",""),
        "机构类型": task.get("机构类型",""),
        "报告文件名": filename,
        "线程指令": f"""研究目标: {name} ({task_id})
技能: $family-office-research
数据库: family_offices.db（workspace 根目录）
研究员脚本: researcher.py

工作流:
1. 运行 python3 researcher.py claim 确认认领到此任务
2. 按 family-office-research 技能的 4 阶段流程撰写深度研究报告
3. 报告保存为: {filename}
4. bash scripts/publish.sh {filename} "{name}" {task_id}
5. python3 researcher.py complete {task_id}
6. 完成后在此线程通知我"""
    }, ensure_ascii=False, indent=2))

    state["threads"].append({
        "thread_id": f"pending_{task_id}",
        "task_id": task_id,
        "name": name,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "status": "ready"
    })
    save_state(state)

def cmd_assign(fo_id):
    """指定认领某个家办"""
    state = load_state()
    ip = db_in_progress_count()
    stuck = db_stuck_count()
    state_active = len([t for t in state["threads"] if t["status"] in ("active","under_review")])
    total_active = max(ip - stuck, 0) + state_active

    if total_active >= MAX_CONCURRENCY:
        print(json.dumps({"status":"blocked","message":f"并发池已满 ({total_active}/{MAX_CONCURRENCY})"}, ensure_ascii=False, indent=2))
        return

    db = get_db()
    try:
        cur = db.execute("SELECT * FROM family_offices WHERE ID = ?", (fo_id,))
        row = cur.fetchone()
    finally:
        db.close()

    if not row:
        print(json.dumps({"status":"error","message":f"未找到 {fo_id}"}, ensure_ascii=False, indent=2))
        return

    task = dict(row)
    name = task.get("机构名称") or task.get("原始机构名称") or "未知"
    filename = f"{fo_id}_{sanitize_filename(name)}_深度研究.md"

    # 标记为 in_progress
    db = get_db()
    try:
        db.execute("""
            UPDATE family_offices SET 研究状态 = 'in_progress', 正在处理 = datetime('now','localtime')
            WHERE ID = ? AND 研究状态 = 'pending'
        """, (fo_id,))
        db.commit()
    finally:
        db.close()

    print(json.dumps({
        "status": "ready",
        "task_id": fo_id,
        "机构名称": name,
        "国家/地区": task.get("国家/地区",""),
        "报告文件名": filename,
        "线程指令": f"""研究目标: {name} ({fo_id})
技能: $family-office-research
数据库: family_offices.db
研究员脚本: researcher.py

工作流:
1. 按 family-office-research 技能的 4 阶段流程撰写深度研究报告
2. 报告保存为: {filename}
3. bash scripts/publish.sh {filename} "{name}" {fo_id}
4. python3 researcher.py complete {fo_id}
5. 完成后在此线程通知我"""
    }, ensure_ascii=False, indent=2))

    state["threads"].append({
        "thread_id": f"pending_{fo_id}",
        "task_id": fo_id,
        "name": name,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "status": "ready"
    })
    save_state(state)

def cmd_complete(fo_id):
    """标记任务完成"""
    subprocess.run(
        [sys.executable, "researcher.py", "complete", fo_id],
        capture_output=True, text=True, cwd=os.path.dirname(DB_PATH)
    )
    state = load_state()
    for t in state["threads"]:
        if t["task_id"] == fo_id and t["status"] in ("active","under_review","ready"):
            t["status"] = "completed"
            t["completed_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            state["history"].append(dict(t))
    state["threads"] = [t for t in state["threads"] if t["status"] != "completed"]
    save_state(state)
    print(json.dumps({"status":"ok","message":f"{fo_id} 标记完成"}, ensure_ascii=False, indent=2))

def cmd_release(fo_id):
    """释放卡住的任务"""
    subprocess.run(
        [sys.executable, "researcher.py", "release", fo_id],
        capture_output=True, text=True, cwd=os.path.dirname(DB_PATH)
    )
    state = load_state()
    state["threads"] = [t for t in state["threads"] if t["task_id"] != fo_id]
    save_state(state)
    print(json.dumps({"status":"ok","message":f"{fo_id} 已释放"}, ensure_ascii=False, indent=2))

def cmd_reclaim():
    """回收超时任务"""
    db = get_db()
    stuck = []
    try:
        cur = db.execute("""
            SELECT ID, 机构名称, 正在处理 FROM family_offices
            WHERE 研究状态 = 'in_progress'
              AND 正在处理 IS NOT NULL
              AND 正在处理 < datetime('now', '-{} minutes', 'localtime')
        """.format(LOCK_TIMEOUT_MINUTES))
        stuck = [dict(r) for r in cur.fetchall()]
        for r in stuck:
            db.execute("UPDATE family_offices SET 研究状态='pending', 正在处理=NULL WHERE ID=?", (r["ID"],))
        db.commit()
    finally:
        db.close()

    if stuck:
        ids = [r["ID"] for r in stuck]
        state = load_state()
        state["threads"] = [t for t in state["threads"] if t["task_id"] not in ids]
        save_state(state)
        print(json.dumps({"status":"ok","回收数量":len(stuck),"已释放":ids}, ensure_ascii=False, indent=2))
    else:
        print(json.dumps({"status":"ok","message":"无超时任务"}, ensure_ascii=False, indent=2))



# ── Batch: 循环调度 ────────────────────────────────────

def cmd_batch():
    """批量调度：一次 launch 多个任务，自动排队"""
    import time

    target = MAX_CONCURRENCY
    if len(sys.argv) > 2 and sys.argv[2].isdigit():
        target = int(sys.argv[2])

    launched = 0
    done = 0

    print(json.dumps({"status":"batch_start","目标":target,"并发上限":MAX_CONCURRENCY}, ensure_ascii=False))
    print("---")

    while done < target:
        ip = db_in_progress_count()
        released = db_stuck_count()
        effective_ip = max(ip - released, 0)
        available = MAX_CONCURRENCY - effective_ip

        while available > 0 and launched < target:
            task = _pick_pending()
            if not task:
                print(json.dumps({"warn":"没有更多 pending 任务了"}, ensure_ascii=False))
                break

            fo_id = task["ID"]
            name = task.get("机构名称","")
            fname = f"NO.{fo_id.split('.')[1] if '.' in fo_id else fo_id}_{safe_name(name)}_深度研究.md"

            _mark_in_progress(fo_id)

            launched += 1
            available -= 1

            print(json.dumps({
                "action": "launched",
                "task_id": fo_id,
                "名称": name,
                "报告文件": fname,
                "已启动": launched,
                "已完成": done,
                "仍需": target - done
            }, ensure_ascii=False))

        if launched == done and launched >= target:
            break

        print(json.dumps({
            "status": "waiting",
            "已启动": launched,
            "已完成": done,
            "进行中": launched - done,
            "目标": target,
            "指令": "跑完后执行: python3 scheduler.py complete <ID>"
        }, ensure_ascii=False))
        print("---")

        time.sleep(15)

        db = get_db()
        try:
            cur = db.execute("SELECT COUNT(*) FROM family_offices WHERE 研究状态 = 'completed'")
            already_completed = cur.fetchone()[0] - 69
            done = already_completed
        finally:
            db.close()

    print(json.dumps({"status":"batch_done","总共完成":done}, ensure_ascii=False))

def _pick_pending():
    db = get_db()
    try:
        cur = db.execute("""
            SELECT * FROM family_offices
            WHERE 研究状态 = 'pending'
            ORDER BY RANDOM() LIMIT 1
        """)
        row = cur.fetchone()
        if row:
            return dict(row)
        return None
    finally:
        db.close()

def _mark_in_progress(fo_id):
    db = get_db()
    try:
        db.execute("""
            UPDATE family_offices
            SET 研究状态 = 'in_progress',
                "正在处理" = datetime('now','localtime')
            WHERE ID = ? AND 研究状态 = 'pending'
        """, (fo_id,))
        db.commit()
    finally:
        db.close()

def safe_name(name):
    safe = "".join(c if c.isalnum() or c in ("-","_",".") else "_" for c in str(name))
    while "__" in safe: safe = safe.replace("__","_")
    return safe.strip("_")

def cmd_history():
    state = load_state()
    hist = state.get("history", [])[-20:]
    print(json.dumps({"已完成任务数":len(state.get("history",[])), "最近20条":hist}, ensure_ascii=False, indent=2))

# ── CLI ────────────────────────────────────────────────────

USAGE = f"""\
🏦 家办研究调度器

用法:
  python3 scheduler.py status       查看全局状态（含并发余量）
  python3 scheduler.py launch       认领 + 输出线程模板
  python3 scheduler.py assign <ID>  指定某家办
  python3 scheduler.py complete <ID> 标记完成
  python3 scheduler.py release <ID>  释放卡住的任务
  python3 scheduler.py reclaim       回收超时任务
  python3 scheduler.py history       查看历史

工作流:
  1. scheduler.py status      → 看并发余量
  2. scheduler.py launch      → 认领 + 生成线程指令
  3. 根据指令创建 Codex 线程
  4. 审核完 → scheduler.py complete <ID>
  5. 重复 2-4

配置: 并发上限 {MAX_CONCURRENCY}, 锁定超时 {LOCK_TIMEOUT_MINUTES}分钟
"""

def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("--help","-h","help"):
        print(USAGE); return
    cmd = sys.argv[1]
    handlers = {"status":cmd_status, "batch":cmd_batch, "launch":cmd_launch, "reclaim":cmd_reclaim, "history":cmd_history}
    if cmd in handlers:
        handlers[cmd]()
    elif cmd in ("assign","complete","release"):
        if len(sys.argv) < 3:
            print(f"用法: python3 scheduler.py {cmd} <ID>"); return
        {"assign":cmd_assign, "complete":cmd_complete, "release":cmd_release}[cmd](sys.argv[2])
    else:
        print(f"未知命令: {cmd}\n{USAGE}")

if __name__ == "__main__":
    main()

# test
