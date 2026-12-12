import { Link } from "react-router-dom";

import { api } from "../api";
import { Button } from "../components/Button";
import { Chip } from "../components/Chip";
import { Icon } from "../components/Icon";
import { Metric, MetricStrip } from "../components/Metric";
import { PageHeader, SectionHead } from "../components/Page";
import { ScanTable } from "../components/ScanTable";
import { usePoll } from "../hooks";
import { num, plural } from "../lib/format";

const METHOD = [
  {
    code: "01",
    title: "Install",
    body: "One extension into a disposable, isolated Chromium profile.",
  },
  {
    code: "02",
    title: "Exercise",
    body: "Declared match patterns become local pages. Every host resolves to loopback.",
  },
  {
    code: "03",
    title: "Uninstall",
    body: "Removed through Chromium itself, leaving the tab and its origins open.",
  },
  {
    code: "04",
    title: "Read",
    body: "Residue is collected, then removed in a fixed ladder to locate its eviction stage.",
  },
];

export default function Overview() {
  const overview = usePoll(() => api.overview(), 6000, []);
  const data = overview.data;
  const stats = data?.stats;
  const scans = data?.scans ?? [];
  const browsers = data?.browsers ?? [];

  return (
    <div className="page page-enter">
      <PageHeader
        kicker={
          <>
            Field ledger <span className="kicker-sep">·</span> 01
          </>
        }
        title={
          <>
            What stays after
            <br />
            the extension is gone.
          </>
        }
        lede={
          <>
            Vestige installs a real extension into a fresh browser profile, exercises
            the pages it declares, uninstalls it, and reads what remains — in page
            storage, cookies, workers, caches and the profile itself.
          </>
        }
        actions={
          <Link to="/new" className="btn btn-primary">
            <span>Begin a scan</span>
            <Icon name="arrow" />
          </Link>
        }
        meta={
          <>
            one scan at a time
            <br />
            profile disposed after read
            <br />
            behavior, not intent
          </>
        }
      />

      {stats?.running ? (
        <Link to={`/scans/${stats.running}`} className="running-banner">
          <span className="live-dot" />
          <span className="running-banner-title">A scan is running</span>
          <span className="running-banner-text">
            Open the live capture to watch stages, requests and storage writes as they
            arrive.
          </span>
          <Icon name="arrow" size={14} className="running-banner-arrow" />
        </Link>
      ) : null}

      <MetricStrip>
        <Metric
          label="Case files"
          value={num(stats?.scans)}
          note={`${num(stats?.complete)} complete`}
        />
        <Metric
          label="Residual objects"
          value={num(stats?.residual)}
          note="present after uninstall"
          tone="amber"
        />
        <Metric
          label="Survived final clear"
          value={num(stats?.persistent)}
          note="persistent across S7"
          tone={(stats?.persistent ?? 0) > 0 ? "rust" : "ink"}
        />
        <Metric
          label="Network attempts"
          value={num(stats?.network_attempts)}
          note="captured on loopback"
        />
      </MetricStrip>

      <section className="method-rail" aria-label="Scan method">
        {METHOD.map((step) => (
          <div className="method-step" key={step.code}>
            <span className="method-code mono">{step.code}</span>
            <div>
              <div className="method-title">{step.title}</div>
              <p>{step.body}</p>
            </div>
          </div>
        ))}
      </section>

      <div className="split">
        <section className="section split-main">
          <SectionHead
            index="02"
            title="Recent case files"
            note={scans.length ? `${plural(scans.length, "scan")} on this machine` : "local only"}
            aside={
              scans.length ? (
                <Link to="/scans" className="text-link">
                  View archive <Icon name="arrow" size={13} />
                </Link>
              ) : undefined
            }
          />
          {scans.length ? (
            <ScanTable scans={scans.slice(0, 7)} />
          ) : (
            <div className="empty-ledger">
              <div className="empty-rule">
                <span className="mono">CASE BOOK · EMPTY</span>
                <span className="mono">NO. 000</span>
              </div>
              <h3>No extension has been read yet.</h3>
              <p>
                Point Vestige at an unpacked folder, a CRX or ZIP, or a Chrome Web
                Store URL. The scan produces a case file with every observed object
                and the stage that removed it.
              </p>
              <div className="empty-actions">
                <Link to="/new" className="btn btn-primary btn-sm">
                  Open the intake form
                  <Icon name="arrow" size={14} />
                </Link>
                {overview.loading ? <span className="muted mono">READING STORE…</span> : null}
              </div>
            </div>
          )}
          {overview.error ? (
            <div className="inline-error">
              <Icon name="alert" size={14} />
              <span>{overview.error}</span>
              <button type="button" className="text-link" onClick={overview.reload}>
                Retry
              </button>
            </div>
          ) : null}
        </section>

        <aside className="section split-side">
          <SectionHead index="03" title="Reading key" />
          <dl className="key-list">
            <div>
              <dt>Residual</dt>
              <dd>Observed after uninstall, before any cleanup operation.</dd>
            </div>
            <div>
              <dt>Persistent</dt>
              <dd>Still present after the final all-site-data clear.</dd>
            </div>
            <div>
              <dt>Evicted</dt>
              <dd>
                The first operation after which the object was no longer observed. Not
                proof that the operation alone caused removal.
              </dd>
            </div>
            <div>
              <dt>Coverage</dt>
              <dd>
                What the scan actually reached. Low coverage is not evidence of
                inactivity.
              </dd>
            </div>
          </dl>

          <div className="side-rule" />

          <div className="engine-list">
            <div className="side-subhead">
              <span>Installed engines</span>
              <Link to="/settings" className="text-link">
                details
              </Link>
            </div>
            {browsers.length ? (
              browsers.map((browser) => (
                <div className="engine-row" key={browser.id}>
                  <span
                    className={`status-dot ${
                      browser.supported ? "is-online" : "is-idle"
                    }`}
                  />
                  <span className="engine-name">{browser.name}</span>
                  <span className="engine-version mono">
                    {browser.version || "unknown"}
                  </span>
                  {!browser.supported ? <Chip tone="muted">limited</Chip> : null}
                </div>
              ))
            ) : (
              <div className="muted small">No browser adapters detected.</div>
            )}
          </div>

          <div className="side-note">
            <span className="side-note-mark">NOTE</span>
            Trigger hostnames map to 127.0.0.1. The local HTTP and HTTPS listeners bind
            ports 80 and 443, so scans run one at a time.
          </div>
        </aside>
      </div>

      <footer className="page-foot">
        <span className="mono">VESTIGE · LOCAL EVIDENCE WORKBENCH</span>
        <span className="mono">EVIDENCE REMAINS UNDER YOUR CONTROL</span>
      </footer>
    </div>
  );
}
