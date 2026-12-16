import { useEffect, useRef, useState } from "react";
import { CheckCircle2, Database, Download, FolderOpen, RefreshCw, UploadCloud } from "lucide-react";
import { api, selectDesktopArchive } from "../api/client";

interface DataHubPageProps {
  onImportComplete: () => void;
}

export function DataHubPage({ onImportComplete }: DataHubPageProps) {
  const [summary, setSummary] = useState<any>(null);
  const [status, setStatus] = useState<any>(null);
  const [pathInput, setPathInput] = useState("");
  const [dragging, setDragging] = useState(false);
  const [err, setErr] = useState("");
  const fileRef = useRef<HTMLInputElement | null>(null);

  const loadSummary = () => api.datahubSummary().then(setSummary);

  useEffect(() => {
    loadSummary();
    api.importStatus().then(setStatus);
  }, []);

  // Poll import progress while running
  useEffect(() => {
    if (!status?.running) return;
    const timer = setInterval(async () => {
      const s = await api.importStatus();
      setStatus(s);
      if (!s.running) {
        clearInterval(timer);
        loadSummary();
        onImportComplete();
      }
    }, 600);
    return () => clearInterval(timer);
  }, [status?.running]);

  const startLocalImport = async (p: string) => {
    setErr("");
    try {
      await api.importLocalPath(p);
      const s = await api.importStatus();
      setStatus(s);
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const handleChooseFile = async () => {
    const desktopPath = await selectDesktopArchive();
    if (desktopPath) {
      setPathInput(desktopPath);
      await startLocalImport(desktopPath);
      return;
    }
    fileRef.current?.click();
  };

  const handleFileUpload = async (file: File) => {
    setErr("");
    try {
      await api.importUpload(file);
      const s = await api.importStatus();
      setStatus(s);
    } catch (e: any) {
      setErr(e.message);
    }
  };

  return (
    <>
      <div className="card">
        <div className="card-header">
          <div className="card-title">
            <UploadCloud size={17} color="var(--accent-body)" />
            增量同步导出包
          </div>
          <button className="btn btn-primary" onClick={handleChooseFile} disabled={status?.running}>
            <FolderOpen size={14} />
            选择 .zip / .xml
          </button>
        </div>

        <input
          ref={fileRef}
          type="file"
          accept=".zip,.xml"
          style={{ display: "none" }}
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) handleFileUpload(f);
          }}
        />

        <div
          className={`dropzone ${dragging ? "dragging" : ""}`}
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            const f = e.dataTransfer.files?.[0];
            if (f) handleFileUpload(f);
          }}
          onClick={handleChooseFile}
        >
          <UploadCloud size={28} color="var(--accent-body)" style={{ marginBottom: 8 }} />
          <div style={{ fontSize: 14, fontWeight: 600 }}>
            将手机导出的 <span className="tabular">导出.zip</span> 拖拽到这里，或点击选择文件
          </div>
          <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 4 }}>
            支持直接读取压缩包流式解析，无需手动解压 1GB XML
          </div>
        </div>

        <div style={{ display: "flex", gap: 8, marginTop: 12 }}>
          <input
            className="input"
            placeholder="或直接粘贴本地路径，如 ./export.zip"
            value={pathInput}
            onChange={(e) => setPathInput(e.target.value)}
          />
          <button
            className="btn"
            style={{ whiteSpace: "nowrap" }}
            disabled={!pathInput.trim() || status?.running}
            onClick={() => startLocalImport(pathInput)}
          >
            <RefreshCw size={14} />
            立即同步路径
          </button>
        </div>

        {err && <div style={{ color: "var(--accent-stress)", fontSize: 12.5, marginTop: 8 }}>{err}</div>}

        {status && (status.running || status.phase === "done" || status.phase === "error") && (
          <div style={{ marginTop: 14, padding: 12, borderRadius: 10, background: "var(--bg-subtle)" }}>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5, marginBottom: 6 }}>
              <span style={{ fontWeight: 600, display: "inline-flex", alignItems: "center", gap: 6 }}>
                {status.phase === "done" && <CheckCircle2 size={15} color="var(--accent-emerald)" />}
                {status.message}
              </span>
              <span className="tabular">{status.percent}%</span>
            </div>
            <div className="progress-track">
              <div className="progress-fill" style={{ width: `${status.percent}%` }} />
            </div>
          </div>
        )}
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <div className="card-title">
              <Database size={16} color="var(--accent-body)" />
              本地数据仓库
            </div>
            <span className="pill pill-neutral tabular">{summary?.db_size_mb ?? "--"} MB</span>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>核心数据表</th>
                  <th>说明</th>
                  <th>清洗后行数</th>
                </tr>
              </thead>
              <tbody>
                {(summary?.inventory || []).map((row: any) => (
                  <tr key={row.table}>
                    <td className="tabular" style={{ fontWeight: 600 }}>{row.table}</td>
                    <td>{row.label}</td>
                    <td className="tabular">{row.rows.toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <div className="card-title">导出 CSV</div>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 9 }}>
            {[
              { table: "body_daily", title: "体成分与体重平滑均线表 (body_daily.csv)" },
              { table: "sleep_nights", title: "每晚睡眠分期与夜间心率血氧表 (sleep_nights.csv)" },
              { table: "stress_daily", title: "个人压力指数与 HRV 基线表 (stress_daily.csv)" },
              { table: "daily_metrics", title: "全维度去重日汇总指标 (daily_metrics.csv)" },
              { table: "workouts", title: "519 次体能训练明细表 (workouts.csv)" },
            ].map((item) => (
              <a
                key={item.table}
                href={`/api/export/csv/${item.table}`}
                download
                className="btn"
                style={{ justifyContent: "space-between", textDecoration: "none" }}
              >
                <span>{item.title}</span>
                <Download size={14} color="var(--accent-body)" />
              </a>
            ))}
          </div>
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <div>
            <div className="card-title">历史导入流水日志</div>
          </div>
        </div>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>导入时间</th>
                <th>源文件</th>
                <th>文件大小</th>
                <th>扫描节点</th>
                <th>写入/更新行</th>
                <th>耗时</th>
                <th>状态</th>
              </tr>
            </thead>
            <tbody>
              {(summary?.batches || []).map((b: any) => (
                <tr key={b.id}>
                  <td className="tabular">{b.imported_at}</td>
                  <td style={{ maxWidth: 320, overflow: "hidden", textOverflow: "ellipsis" }}>{b.source_path}</td>
                  <td className="tabular">{b.file_size_mb} MB</td>
                  <td className="tabular">{b.elements_scanned.toLocaleString()}</td>
                  <td className="tabular">{b.new_records.toLocaleString()}</td>
                  <td className="tabular">{b.duration_sec} s</td>
                  <td><span className="pill pill-emerald">{b.status}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
