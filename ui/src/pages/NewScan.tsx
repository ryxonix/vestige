import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { api, errorMessage } from "../api";
import { Button } from "../components/Button";
import { Chip } from "../components/Chip";
import { Icon } from "../components/Icon";
import { ExtensionMark } from "../components/ExtensionMark";
import { PageHeader, SectionHead, CopyButton } from "../components/Page";
import { useHealth, usePoll } from "../hooks";
import { SOURCE_KIND_LABELS } from "../lib/labels";
import { shortHash } from "../lib/format";
import type { BrowserInfo, BundlePreview } from "../types";

function Toggle({
  checked,
  onChange,
  label,
  description,
  disabled,
}: {
  checked: boolean;
  onChange: (value: boolean) => void;
  label: string;
  description: string;
  disabled?: boolean;
}) {
  return (
    <div className={`option-row ${disabled ? "is-disabled" : ""}`}>
      <div className="option-copy">
        <div className="option-label">{label}</div>
        <p className="option-note">{description}</p>
      </div>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={label}
        className={`switch ${checked ? "is-on" : ""}`}
        onClick={() => onChange(!checked)}
        disabled={disabled}
      >
        <span className="switch-knob" />
      </button>
    </div>
  );
}

function BrowserOption({
  browser,
  selected,
  onSelect,
}: {
  browser: BrowserInfo;
  selected: boolean;
  onSelect: () => void;
}) {
  return (
    <label
      className={`browser-option ${selected ? "is-selected" : ""} ${
        !browser.supported ? "is-disabled" : ""
      }`}
    >
      <input
        type="radio"
        name="browser"
        value={browser.id}
        checked={selected}
        onChange={onSelect}
        disabled={!browser.supported}
      />
      <span className="radio-mark" aria-hidden="true">
        <span />
      </span>
      <span className="browser-copy">
        <span className="browser-name">
          {browser.name}
          {browser.id === "playwright" ? (
            <span className="recommend">recommended</span>
          ) : null}
        </span>
        <span className="browser-meta mono">
          {browser.version || "version unknown"}
          {browser.family ? ` · ${browser.family}` : ""}
        </span>
      </span>
      <Chip tone={browser.supported ? "green" : "muted"}>
        {browser.supported ? "full" : "experimental"}
      </Chip>
    </label>
  );
}

export default function NewScan() {
  const navigate = useNavigate();
  const browsersQuery = usePoll(() => api.browsers(), 30_000, []);
  const health = useHealth(4000);
  const browsers = browsersQuery.data?.browsers ?? [];
  const running = health.data?.running ?? null;

  const [source, setSource] = useState("");
  const [bundle, setBundle] = useState<BundlePreview | null>(null);
  const [inspectedSource, setInspectedSource] = useState<string | null>(null);
  const [inspectError, setInspectError] = useState<string | null>(null);
  const [inspecting, setInspecting] = useState(false);

  const [browserId, setBrowserId] = useState("");
  const [triggerLimit, setTriggerLimit] = useState(8);
  const [headless, setHeadless] = useState(true);
  const [keepProfile, setKeepProfile] = useState(false);

  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);

  const supported = useMemo(() => browsers.filter((browser) => browser.supported), [browsers]);

  useEffect(() => {
    if (browsers.length === 0) return;
    const current = browsers.find((browser) => browser.id === browserId);
    if (current?.supported) return;
    const preferred =
      supported.find((browser) => browser.id === "playwright") ?? supported[0];
    if (preferred) setBrowserId(preferred.id);
  }, [browsers, browserId, supported]);

  const selectedBrowser = browsers.find((browser) => browser.id === browserId);
  const isCurrent = bundle !== null && inspectedSource === source.trim();
  const canStart =
    Boolean(isCurrent) && Boolean(browserId) && !starting && !running && !inspecting;

  const changeSource = (value: string) => {
    setSource(value);
    setStartError(null);
    if (bundle && value.trim() !== inspectedSource) {
      setBundle(null);
      setInspectedSource(null);
      setInspectError(null);
    }
  };

  const inspect = async () => {
    const trimmed = source.trim();
    if (!trimmed) {
      setInspectError("Enter a folder, package or Chrome Web Store address.");
      return;
    }
    setInspecting(true);
    setInspectError(null);
    setStartError(null);
    try {
      const preview = await api.inspect(trimmed);
      setBundle(preview);
      setInspectedSource(trimmed);
    } catch (error) {
      setBundle(null);
      setInspectedSource(null);
      setInspectError(errorMessage(error));
    } finally {
      setInspecting(false);
    }
  };

  const start = async () => {
    if (!inspectedSource || !browserId) return;
    setStarting(true);
    setStartError(null);
    try {
      const scan = await api.createScan({
        source: inspectedSource,
        browser_id: browserId,
        headless,
        trigger_limit: triggerLimit,
        keep_profile: keepProfile,
      });
      navigate(`/scans/${scan.id}`);
    } catch (error) {
      setStartError(errorMessage(error));
      setStarting(false);
    }
  };

  const sourceKind = bundle ? SOURCE_KIND_LABELS[bundle.source_kind] ?? bundle.source_kind : "";

  return (
    <div className="page page-enter">
      <PageHeader
        kicker={
          <>
            Intake <span className="kicker-sep">·</span> 02
          </>
        }
        title="Read one extension."
        lede={
          <>
            Vestige works from the extension itself, not a catalogue entry. Provide an
            unpacked folder, a CRX, XPI or ZIP package, or a Chrome Web Store URL. The
            extension is copied into the case file before anything runs.
          </>
        }
        meta={
          <>
            {supported.length} usable engine{supported.length === 1 ? "" : "s"}
            <br />
            local HTTP + HTTPS triggers
            <br />
            one scan at a time
          </>
        }
      />

      {running ? (
        <div className="running-banner is-blocking">
          <span className="live-dot" />
          <span className="running-banner-title">A scan is already running</span>
          <span className="running-banner-text">
            The trigger listeners need ports 80 and 443. Finish or cancel the current
            case before starting another.
          </span>
          <Link to={`/scans/${running}`} className="btn btn-ghost btn-sm">
            Open live capture
            <Icon name="arrow" size={13} />
          </Link>
        </div>
      ) : null}

      <div className="intake-grid">
        <div className="intake-form">
          <section className="form-section">
            <SectionHead
              index="01"
              title="Extension source"
              note="folder · crx · zip · xpi · store url"
            />
            <div className="source-row">
              <div className="source-field">
                <Icon name="folder" size={15} />
                <input
                  className="source-input mono"
                  value={source}
                  onChange={(event) => changeSource(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" && !inspecting) void inspect();
                  }}
                  placeholder="F:\extensions\my-extension  ·  package.crx  ·  chromewebstore.google.com/…"
                  spellCheck={false}
                  aria-label="Extension source"
                />
                {source ? (
                  <button
                    type="button"
                    className="search-clear"
                    onClick={() => changeSource("")}
                    aria-label="Clear source"
                  >
                    <Icon name="close" size={12} />
                  </button>
                ) : null}
              </div>
              <Button
                variant="secondary"
                onClick={() => void inspect()}
                disabled={inspecting || !source.trim()}
              >
                {inspecting ? "Reading…" : "Read manifest"}
              </Button>
            </div>
            {inspecting ? (
              <div className="indeterminate" aria-label="Reading extension">
                <span />
              </div>
            ) : null}
            <p className="field-note">
              An unpacked directory is copied as-is. A CRX or archive is unpacked. A
              store URL or ID is fetched from the Chrome Web Store. The declared
              extension ID is preserved when the manifest carries a key.
            </p>
            {inspectError ? (
              <div className="inline-error">
                <Icon name="alert" size={14} />
                <span>{inspectError}</span>
              </div>
            ) : null}
            {browsersQuery.error ? (
              <div className="inline-error">
                <Icon name="alert" size={14} />
                <span>Could not list browsers: {browsersQuery.error}</span>
                <button type="button" className="text-link" onClick={browsersQuery.reload}>
                  Retry
                </button>
              </div>
            ) : null}
          </section>

          <section className="form-section">
            <SectionHead index="02" title="Browser engine" note="disposable profile" />
            <div className="browser-options" role="radiogroup" aria-label="Browser engine">
              {browsers.map((browser) => (
                <BrowserOption
                  key={browser.id}
                  browser={browser}
                  selected={browser.id === browserId}
                  onSelect={() => setBrowserId(browser.id)}
                />
              ))}
              {browsers.length === 0 && !browsersQuery.loading ? (
                <div className="empty-inline">
                  No Chromium-family browser was detected. Run{" "}
                  <code>python -m playwright install chromium</code> and retry.
                </div>
              ) : null}
            </div>
            <p className="field-note">
              Every scan uses a new profile under the case directory. Your daily
              browser profile is never opened or modified.
            </p>
          </section>

          <section className="form-section">
            <SectionHead index="03" title="Capture options" note="bounded by default" />
            <div className="option-stack">
              <div className="option-row">
                <div className="option-copy">
                  <div className="option-label">Trigger page limit</div>
                  <p className="option-note">
                    Maximum pages generated from the extension's declared match
                    patterns. Higher limits widen coverage and scan time.
                  </p>
                </div>
                <div className="stepper" role="group" aria-label="Trigger page limit">
                  <button
                    type="button"
                    className="stepper-button"
                    onClick={() => setTriggerLimit((value) => Math.max(1, value - 1))}
                    disabled={triggerLimit <= 1}
                    aria-label="Decrease trigger page limit"
                  >
                    <Icon name="minus" size={13} />
                  </button>
                  <span className="stepper-value mono">{triggerLimit}</span>
                  <button
                    type="button"
                    className="stepper-button"
                    onClick={() => setTriggerLimit((value) => Math.min(20, value + 1))}
                    disabled={triggerLimit >= 20}
                    aria-label="Increase trigger page limit"
                  >
                    <Icon name="plus" size={13} />
                  </button>
                </div>
              </div>
              <Toggle
                checked={headless}
                onChange={setHeadless}
                label="Headless capture"
                description="Run without a visible browser window. Turn this off to watch the disposable profile work."
              />
              <Toggle
                checked={keepProfile}
                onChange={setKeepProfile}
                label="Retain the disposable profile"
                description="Keep the raw Chromium profile after the read. Useful for deeper disk follow-up; hundreds of megabytes per scan."
              />
            </div>
          </section>

          <section className="form-section">
            <SectionHead index="04" title="Start" note="what will happen" />
            <div className="safety-note">
              <span className="safety-mark mono">SAFETY</span>
              <p>
                Every hostname in the trigger plan maps to <code>127.0.0.1</code>. The
                local HTTP and HTTPS listeners do not forward traffic. No extension
                request reaches the public internet through Vestige.
              </p>
            </div>
            <div className="start-row">
              <Button
                variant="primary"
                size="md"
                onClick={() => void start()}
                disabled={!canStart}
                icon={<Icon name="arrow" size={15} />}
                title={
                  running
                    ? "Another scan is running"
                    : !isCurrent
                      ? "Read a source first"
                      : undefined
                }
              >
                {starting ? "Starting…" : "Begin evidence scan"}
              </Button>
              <div className="start-state">
                {running ? (
                  <span>Blocked by a running scan.</span>
                ) : !isCurrent ? (
                  <span>Read the source to unlock the scan.</span>
                ) : selectedBrowser ? (
                  <span>
                    {selectedBrowser.name} ·{" "}
                    {headless ? "headless" : "visible window"} · up to {triggerLimit}{" "}
                    trigger page{triggerLimit === 1 ? "" : "s"}
                  </span>
                ) : (
                  <span>Select a browser engine.</span>
                )}
              </div>
            </div>
            {startError ? (
              <div className="inline-error">
                <Icon name="alert" size={14} />
                <span>{startError}</span>
              </div>
            ) : null}
          </section>
        </div>

        <aside className="intake-side">
          <div className="dossier">
            <div className="dossier-head">
              <span className="kicker">Specimen preview</span>
              <span className="mono dossier-state">
                {inspecting ? "READING" : isCurrent ? "READY" : "WAITING"}
              </span>
            </div>

            {bundle && isCurrent ? (
              <div className="dossier-body">
                <div className="dossier-identity">
                  <ExtensionMark
                    name={bundle.name}
                    iconUrl={bundle.icon_url}
                    size="lg"
                  />
                  <div>
                    <h2 className="dossier-name">{bundle.name}</h2>
                    <div className="dossier-sub mono">
                      v{bundle.version || "?"} · MV{bundle.manifest_version}
                    </div>
                  </div>
                </div>

                <div className="dossier-chips">
                  <Chip tone="ink">{sourceKind}</Chip>
                  {bundle.description ? (
                    <p className="dossier-description">{bundle.description}</p>
                  ) : null}
                </div>

                <dl className="fact-list">
                  <div>
                    <dt>Extension ID</dt>
                    <dd className="mono">
                      {bundle.extension_id || "assigned at install"}
                      {bundle.extension_id ? (
                        <CopyButton value={bundle.extension_id} label="ID" />
                      ) : null}
                    </dd>
                  </div>
                  <div>
                    <dt>Tree hash</dt>
                    <dd className="mono" title={bundle.tree_hash}>
                      {shortHash(bundle.tree_hash)}
                      <CopyButton value={bundle.tree_hash} label="hash" />
                    </dd>
                  </div>
                  <div>
                    <dt>Background</dt>
                    <dd className="mono">{bundle.service_worker || "none declared"}</dd>
                  </div>
                  <div>
                    <dt>Content matches</dt>
                    <dd className="mono">
                      {bundle.content_matches.length
                        ? `${bundle.content_matches.length} pattern${
                            bundle.content_matches.length === 1 ? "" : "s"
                          }`
                        : "none declared"}
                    </dd>
                  </div>
                  <div>
                    <dt>Host permissions</dt>
                    <dd className="mono">
                      {bundle.host_permissions.length
                        ? `${bundle.host_permissions.length} pattern${
                            bundle.host_permissions.length === 1 ? "" : "s"
                          }`
                        : "none declared"}
                    </dd>
                  </div>
                </dl>

                <div className="dossier-block">
                  <h3>Declared capabilities</h3>
                  <div className="cap-list">
                    {bundle.capabilities.length ? (
                      bundle.capabilities.map((capability) => (
                        <Chip key={capability.key} tone="rust" title={capability.token}>
                          {capability.label}
                        </Chip>
                      ))
                    ) : (
                      <span className="muted small">
                        No broad capability matched the manifest.
                      </span>
                    )}
                  </div>
                </div>

                <div className="dossier-block">
                  <h3>Declared matches</h3>
                  <div className="match-list">
                    {bundle.all_matches.length ? (
                      bundle.all_matches.slice(0, 8).map((match) => (
                        <code key={match} className="match-chip">
                          {match}
                        </code>
                      ))
                    ) : (
                      <span className="muted small">No host or content match patterns.</span>
                    )}
                    {bundle.all_matches.length > 8 ? (
                      <span className="muted small">
                        +{bundle.all_matches.length - 8} more
                      </span>
                    ) : null}
                  </div>
                </div>

                {bundle.warnings.length ? (
                  <div className="dossier-warnings">
                    {bundle.warnings.map((warning) => (
                      <div className="dossier-warning" key={warning}>
                        <Icon name="alert" size={13} />
                        <span>{warning}</span>
                      </div>
                    ))}
                  </div>
                ) : null}

                {bundle.manifest_version !== 3 ? (
                  <div className="dossier-warnings">
                    <div className="dossier-warning">
                      <Icon name="alert" size={13} />
                      <span>
                        Manifest V{bundle.manifest_version} may be refused by current
                        Chromium builds. The scan will report an install failure honestly.
                      </span>
                    </div>
                  </div>
                ) : null}
              </div>
            ) : (
              <div className="dossier-empty">
                <div className="dossier-placeholder" aria-hidden="true">
                  <span className="placeholder-cross">+</span>
                  <span className="placeholder-title mono">NO SPECIMEN LOADED</span>
                  <span className="placeholder-lines">
                    <i />
                    <i />
                    <i />
                    <i />
                  </span>
                </div>
                <p>
                  Read a source to inspect its manifest, declared capabilities and
                  match patterns before anything is installed.
                </p>
                <p className="muted small">
                  A preview is a read-only copy. No browser is launched at this step.
                </p>
              </div>
            )}
          </div>

          <div className="side-note">
            <span className="side-note-mark">BOUNDARY</span>
            Vestige measures behavior in a synthetic, loopback-only environment. It
            cannot prove an extension is safe, and a quiet scan is not proof of
            inactivity.
          </div>
        </aside>
      </div>
    </div>
  );
}
