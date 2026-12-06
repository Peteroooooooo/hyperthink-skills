# [01-写码地狱题] 单文件零依赖 MVCC + WAL 事务型 KV 存储引擎（`mvcc_wal.py`）

## 目标
仅使用 **Python 3.12 标准库**（禁止任何第三方包），在指定路径实现一个生产级、线程安全、支持 **Snapshot Isolation (MVCC)**、**First-Committer-Wins 写写冲突检测**、**嵌套 Savepoint**、**带 CRC32 校验与断尾容错的 WAL 持久化** 以及 **并发安全在线 Compaction** 的事务型 KV 引擎。

## 必须实现的精确公共接口契约

1. **异常类**：
   - `class MVCCError(Exception): pass`
   - `class WriteConflictError(MVCCError): pass`
   - `class TransactionClosedError(MVCCError): pass`
   - `class SavepointError(MVCCError): pass`

2. **`class MVCCStore`**
   - `__init__(self, db_dir: str | Path)`：在 `db_dir` 下初始化存储目录（不存在则创建）并执行 WAL/快照崩溃恢复。
   - `begin() -> Transaction`：开启新事务，获取当前已提交版本号作为只读快照视图（Snapshot Isolation）。
   - `compact() -> None`：将当前已提交状态物化为新检查点并安全截断/轮转旧 WAL；**必须保证正在进行中的活跃读事务快照不被破坏，且后续重启恢复数据完整**。
   - `close() -> None`：刷新并关闭所有打开的文件句柄（Windows 下关闭后应立即可重开/移动目录）。
   - 支持上下文管理器（`with MVCCStore(path) as db:`）。

3. **`class Transaction`**
   - `get(self, key: str, default: Any = None) -> Any`：在当前事务快照 + 本事务未提交写入视图中读取 `key`（支持任意 JSON 可序列化值，包括 `None`/`0`/`False`/`""`/`[]`/`{}`，需区分“值为 `None`”与“键不存在”）。
   - `put(self, key: str, value: Any) -> None`：在当前事务内写入 `key -> value`（事务已提交/回滚则抛 `TransactionClosedError`）。
   - `delete(self, key: str) -> None`：在当前事务内删除 `key`（即使键原本不存在也不报错；本事务后续 `get` 应返回 `default`）。
   - `keys(self, prefix: str = "") -> list[str]`：返回当前事务快照 + 本事务本地变更下所有以 `prefix` 开头的存活键（升序排序，无幽灵读）。
   - `scan(self, prefix: str = "") -> list[tuple[str, Any]]`：同上，返回升序 `(key, value)` 列表。
   - `savepoint(self, name: str) -> None`：在当前事务内创建命名保存点（允许同名覆盖或嵌套栈语义，空名抛 `SavepointError`）。
   - `rollback_to(self, name: str) -> None`：回滚到最近一个名为 `name` 的保存点（保留该保存点以便可再次回滚，销毁其之后创建的更内层保存点；**仅恢复该保存点之后的本地写入，并释放被回滚键的写集冲突跟踪**；不存在则抛 `SavepointError`）。
   - `release_savepoint(self, name: str) -> None`：释放名为 `name` 及其之后的更内层保存点（保留已做的写入；不存在则抛 `SavepointError`）。
   - `commit(self) -> int`：
     - 若本事务无任何写操作，可直接以只读事务提交并返回当前版本号（不写多余 WAL）；
     - 若有写操作，必须执行 **First-Committer-Wins** 校验：只要本事务写集（`put` 与 `delete` 涉及的所有最终生效键）中任意键在本事务 `start_version` 之后被其他已提交事务修改/删除过，必须**原子中止并抛 `WriteConflictError`**（且不能污染磁盘 WAL 或内存状态）；
     - 校验通过后，将本次变更原子追加写入带 **CRC32 校验** 的 WAL 并 `fsync`，推进全局版本号并返回新提交版本号；
     - 重复调用 `commit()` 或在 `rollback()` 后调用均抛 `TransactionClosedError`。
   - `rollback(self) -> None`：丢弃本事务全部未提交变更并关闭事务（幂等或二次操作抛 `TransactionClosedError` 均可，但回滚后 `get/put/delete/commit` 必须抛 `TransactionClosedError`）。
   - 支持上下文管理器：`with db.begin() as tx:` 正常退出时若未显式 `commit/rollback` 自动 `rollback`（防止静默提交）；异常退出时自动 `rollback`。

## 硬性验收边界（供参考，隐藏 20 条对抗测试将逐项轰炸）
- 严禁出现脏读、不可重复读、幻读（`keys`/`scan` 也必须满足快照隔离）；
- 写-写冲突、写-删冲突、删-写冲突必须严格触发 `WriteConflictError`；
- 回滚到 savepoint 后，若某键最终不再被本事务修改，不得因历史曾写过而误报冲突；
- WAL 末尾遭遇截断半行、随机垃圾字节或单字节翻转（CRC 损坏）时，重启恢复必须跳过损坏尾部并完整恢复之前所有已提交事务；
- 8 线程高并发银行转账压测下总额严格守恒、零死锁、零数据损坏。
