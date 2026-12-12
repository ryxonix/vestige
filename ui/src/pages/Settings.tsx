import { Link } from "react-router-dom";

import { api } from "../api";
import { Button } from "../components/Button";
import { Chip } from "../components/Chip";
import { Icon } from "../components/Icon";
import { CopyButton, PageHeader, SectionHead } from "../components/Page";
import { useHealth, usePoll } from "../hooks";
import { num, plural } from "../lib/format";

const SUPPORT = [
  {
    family: "Chromium family",
    status: "Full support",
    tone: "green" as const,
    body:
      "Chrome, Chromium, Edge, Brave, Opera, Vivaldi and the managed Playwright build. Runtime install and uninstall use the Chrome DevTools Protocol extension commands.",
  },
  {
    family: "Firefox",
    status: "Experimental",
    tone: "amber" as const,
    body:
      "The Firefox adapter is experimental. Extension installation and policy differ from Chromium, and it is not part of the verified support claim for this build.",
  },
  {
    family: "Safari",
    status: "Not supported",
    tone: "muted" as const,
    body:
      "Safari extensions are packaged and distributed through Apple's system. There is no equivalent disposable unpacked install path, so Vestige does not claim Safari coverage.",
  },
];

export default function Settings() {
  const health = useHealth(8000);
  const browsersQuery = usePoll(() => api.browsers(), 30_000, []);
  const overview = usePoll(() => api.overview(), 30_000, []);
  const browsers = browsersQuery.data?.browsers ?? [];
  const dataRoot = health.data?.data_root ?? "…";
  const stats = overview.data?.stats;

  return (
    <div className="page page-enter">
      <PageHeader
        kicker={
          <>
            Settings <span className="kicker-sep">·</span> 04
          </>
        }
        title="The workbench, locally."
        lede={
          <>
            Vestige runs entirely on this machine. The API is a local process, evidence
            lives in a plain directory, and no scan data is sent to a service. This page
            describes the boundary as much as the configuration.
          </>
        }
        meta={
          <>
            engine {health.data?.version ?? "…"}
            <br />
            {stats ? `${num(stats.scans)} ${plural(stats.scans, "case file")}` : "reading store…"}
            <br />
            local only
          </>
        }
      />

      <div className="settings-grid">
        <section className="section settings-main">
          <SectionHead index="01" title="Storage" note="the evidence directory" />
          <div className="path-block">
            <span className="filter-label mono">Data root</span>
            <code>{dataRoot}</code>
            <CopyButton value={dataRoot} label="copy path" />
          </div>
          <p className="note-copy">
            Every case is a self-contained folder. The raw profile is deleted after its
            disk manifest is read unless retention was requested on the scan. Delete a
            case from its detail page to remove the entire folder.
          </p>
          <pre className="data-layout">{`scans/
  <scan-id>/
    scan.json            case manifest and result
    events.jsonl         append-only run log
    evidence/            artifacts, requests, storage events, mutations
    report.html          standalone evidence report
    profile/             only when retention was requested`}</pre>

          <SectionHead index="02" title="Engine" note="local process" />
          <dl className="fact-list settings-facts">
            <div>
              <dt>API</dt>
              <dd className="mono">127.0.0.1 · local FastAPI process</dd>
            </div>
            <div>
              <dt>Version</dt>
              <dd className="mono">{health.data?.version ?? "unknown"}</dd>
            </div>
            <div>
              <dt>Trigger listeners</dt>
              <dd className="mono">127.0.0.1:80 · 127.0.0.1:443 · loopback only</dd>
            </div>
            <div>
              <dt>Concurrency</dt>
              <dd className="mono">one scan at a time</dd>
            </div>
            <div>
              <dt>Case files</dt>
              <dd className="mono">
                {stats ? `${num(stats.scans)} total · ${num(stats.complete)} complete` : "…"}
              </dd>
            </div>
          </dl>

          <SectionHead
            index="03"
            title="Browser engines"
            note="detected on this machine"
            aside={
              <Button
                variant="quiet"
                size="sm"
                onClick={browsersQuery.reload}
                icon={<Icon name="refresh" size={12} />}
              >
                Refresh
              </Button>
            }
          />
          <div className="table-scroll">
            <table className="ledger-table browser-table">
              <thead>
                <tr>
                  <th>Engine</th>
                  <th style={{ width: 150 }}>Version</th>
                  <th style={{ width: 100 }}>Status</th>
                  <th>Note</th>
                </tr>
              </thead>
              <tbody>
                {browsers.map((browser) => (
                  <tr key={browser.id}>
                    <td>
                      <div className="browser-table-name">{browser.name}</div>
                      <div className="mono muted path-line" title={browser.path ?? ""}>
                        {browser.path ?? "managed runtime not installed"}
                      </div>
                    </td>
                    <td className="mono">{browser.version || "unknown"}</td>
                    <td>
                      <Chip tone={browser.supported ? "green" : "amber"}>
                        {browser.supported ? "usable" : "limited"}
                      </Chip>
                    </td>
                    <td className="muted detail-cell">{browser.note || "—"}</td>
                  </tr>
                ))}
                {browsers.length === 0 ? (
                  <tr>
                    <td colSpan={4} className="muted">
                      No browser adapters detected.
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>
          {browsersQuery.error ? (
            <div className="inline-error">
              <Icon name="alert" size={14} />
              <span>{browsersQuery.error}</span>
            </div>
          ) : null}
          <p className="note-copy">
            The managed Chromium runtime is the most reproducible target. A branded
            browser is scanned through its own binary but always with a new profile under
            the case directory.
          </p>
        </section>

        <aside className="section settings-side">
          <SectionHead index="04" title="Support matrix" />
          <div className="support-list">
            {SUPPORT.map((row) => (
              <div className="support-row" key={row.family}>
                <div className="support-head">
                  <span className="support-family">{row.family}</span>
                  <Chip tone={row.tone}>{row.status}</Chip>
                </div>
                <p>{row.body}</p>
              </div>
            ))}
          </div>

          <div className="side-rule" />

          <div className="side-subhead">
            <span>Evidence boundary</span>
          </div>
          <p className="side-copy">
            A scan exercises the extension on synthetic pages built from its declared
            match patterns. It measures behavior and residue in that controlled profile.
            It is not a malware verdict, a reputation score, or a claim about every site
            an extension can touch.
          </p>
          <p className="side-copy">
            Low coverage is reported as low coverage. A quiet scan is never presented as
            proof of inactivity.
          </p>

          <div className="side-rule" />

          <div className="side-subhead">
            <span>Project</span>
          </div>
          <div className="link-list">
            <a
              href="https://github.com/ryxonix/vestige"
              target="_blank"
              rel="noreferrer"
              className="link-row"
            >
              <span>
                <span className="link-title">Source repository</span>
                <span className="link-sub mono">github.com/ryxonix/vestige</span>
              </span>
              <Icon name="arrowUpRight" size={14} />
            </a>
            <a
              href="https://ryxonix.github.io/vestige/"
              target="_blank"
              rel="noreferrer"
              className="link-row"
            >
              <span>
                <span className="link-title">Published evidence</span>
                <span className="link-sub mono">canonical and dual-attribution reports</span>
              </span>
              <Icon name="arrowUpRight" size={14} />
            </a>
            <Link to="/new" className="link-row">
              <span>
                <span className="link-title">Begin a scan</span>
                <span className="link-sub mono">one extension · disposable profile</span>
              </span>
              <Icon name="arrow" size={14} />
            </Link>
          </div>

          <div className="side-note">
            <span className="side-note-mark">NOTE</span>
            Closing the app stops the local engine. An interrupted scan is marked as
            interrupted on next launch; its partial evidence is retained.
          </div>
        </aside>
      </div>
    </div>
  );
}
