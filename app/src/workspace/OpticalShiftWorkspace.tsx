import { useEffect, useMemo, useRef, useState, type ChangeEvent } from "react";
import { Check, Download, Layers, SlidersHorizontal, Upload } from "lucide-react";
import { downloadBlob } from "./download";
import { HexColorInput } from "./HexColorInput";
import { canExport, parseDecimalInRange, tdFieldError, WIDTH_RANGE, widthFieldError } from "./fields";
import { decodeImageFile, imageAcceptList } from "./imageInput";
import {
  DEFAULT_SPOOLS,
  SLOT_ROLES,
  SPOOL_CHANNELS,
  TD_RANGE,
  opticalShiftPlanner,
  previewAspect,
  spoolSetProblem,
  type OpticalShiftPlan,
  type SpoolChannel,
  type SpoolSet,
  type ViewSide
} from "./planner";
import "./workspace.css";

type PictureSlot = "front" | "tilt" | "tiltRight";
type Picture = { name: string; data: ImageData; thumbnail: string };

const PICTURE_SLOTS: { slot: PictureSlot; title: string; hint: string }[] = [
  { slot: "front", title: "Front picture", hint: "Seen straight on" },
  { slot: "tilt", title: "Tilt picture", hint: "Seen from the side" },
  { slot: "tiltRight", title: "Right picture (optional)", hint: "A different picture from the right side" }
];

const MAX_TILT = 60;

// The planner reads pixel values as stored, like the Python planner: EXIF-rotated, no colour management, alpha not
// premultiplied (src/opticalshift/targets.ts composites transparent pixels over white as Pillow does). The 2D canvas
// below may still store pixels premultiplied, so a semi-transparent pixel can come back a code value or so away from
// what Pillow reads; opaque pixels are exact.
const decodeAsStored = (file: File) =>
  createImageBitmap(file, { imageOrientation: "from-image", colorSpaceConversion: "none", premultiplyAlpha: "none" });

async function readPicture(file: File): Promise<Picture> {
  const decoded = await decodeImageFile(file, decodeAsStored);
  const canvas = document.createElement("canvas");
  canvas.width = decoded.width;
  canvas.height = decoded.height;
  const context = canvas.getContext("2d", { willReadFrequently: true });
  if (!context) throw new Error("This picture could not be read.");
  context.drawImage(decoded, 0, 0);
  if ("close" in decoded && typeof decoded.close === "function") decoded.close();
  const data = context.getImageData(0, 0, canvas.width, canvas.height);
  const thumb = document.createElement("canvas");
  const scale = 96 / Math.max(canvas.width, canvas.height);
  thumb.width = Math.max(1, Math.round(canvas.width * scale));
  thumb.height = Math.max(1, Math.round(canvas.height * scale));
  thumb.getContext("2d")?.drawImage(canvas, 0, 0, thumb.width, thumb.height);
  return { name: file.name, data, thumbnail: thumb.toDataURL("image/png") };
}

function formatMinutes(minutes: number): string {
  const hours = Math.floor(minutes / 60);
  const rest = Math.round(minutes % 60);
  return hours > 0 ? `${hours} h ${rest} min` : `${rest} min`;
}

function exportStem(front: Picture | undefined): string {
  const stem = (front?.name ?? "").replace(/\.[^./]*$/, "").replace(/[^\w.-]+/g, "-").replace(/^-+|-+$/g, "");
  return `${stem || "opticalshift"}-opticalshift`;
}

export function OpticalShiftWorkspace({ hidden = false }: { hidden?: boolean }) {
  const [pictures, setPictures] = useState<Partial<Record<PictureSlot, Picture>>>({});
  const [pictureError, setPictureError] = useState<string | null>(null);
  const [spools, setSpools] = useState<SpoolSet>(DEFAULT_SPOOLS);
  const [tdDrafts, setTdDrafts] = useState<Record<SpoolChannel, string>>(
    () => Object.fromEntries(SPOOL_CHANNELS.map((channel) => [channel, String(DEFAULT_SPOOLS[channel].td)])) as Record<SpoolChannel, string>
  );
  const [widthMm, setWidthMm] = useState(100);
  const [widthDraft, setWidthDraft] = useState("100");
  const [angle, setAngle] = useState(0);
  const [side, setSide] = useState<ViewSide>("left");
  const [stageSize, setStageSize] = useState({ width: 0, height: 0 });
  const [plan, setPlan] = useState<OpticalShiftPlan | null>(null);
  // The inputs (planKey) the shown plan was made from: Export is offered only while they are the current ones.
  const [planInputs, setPlanInputs] = useState<unknown>(null);
  const [planning, setPlanning] = useState(false);
  const [progress, setProgress] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const [planError, setPlanError] = useState<string | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);
  const inputRefs = useRef<Partial<Record<PictureSlot, HTMLInputElement | null>>>({});
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const stageRef = useRef<HTMLDivElement | null>(null);
  const planner = opticalShiftPlanner();
  const spoolProblem = spoolSetProblem(spools);
  const ready = Boolean(pictures.front && pictures.tilt) && !spoolProblem;

  // Plan again whenever the inputs change (debounced: typing a TD should not start a plan per key).
  const planKey = useMemo(() => ({ pictures, spools, widthMm }), [pictures, spools, widthMm]);
  useEffect(() => {
    if (!planner || !ready || !pictures.front || !pictures.tilt) {
      setPlan(null);
      setPlanInputs(null);
      return;
    }
    let cancelled = false;
    const inputs = planKey;
    const timer = window.setTimeout(() => {
      setPlanning(true);
      setPlanError(null);
      setExportError(null);
      setProgress(null);
      planner
        .plan({ front: pictures.front!.data, tilt: pictures.tilt!.data, tiltRight: pictures.tiltRight?.data, spools, widthMm }, (message) => { if (!cancelled) setProgress(message); })
        .then((result) => {
          if (cancelled) return;
          setPlan(result);
          setPlanInputs(inputs);
        })
        .catch((cause: unknown) => {
          if (cancelled) return;
          // The last plan no longer matches the inputs: drop it, so neither the view nor Export shows it.
          setPlan(null);
          setPlanInputs(null);
          setPlanError(cause instanceof Error ? cause.message : String(cause));
        })
        .finally(() => { if (!cancelled) setPlanning(false); });
    }, 500);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
    // planKey carries every input of the plan.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [planner, ready, planKey]);

  // The view is drawn to fit its panel, so follow the panel's size (measured in whole pixels, once per frame).
  useEffect(() => {
    const stage = stageRef.current;
    if (!stage) return;
    const observer = new ResizeObserver(() => {
      const { clientWidth: width, clientHeight: height } = stage;
      setStageSize((current) => (current.width === width && current.height === height ? current : { width, height }));
    });
    observer.observe(stage);
    return () => observer.disconnect();
  }, []);

  // Draw the simulated view for the current angle, side and panel size.
  useEffect(() => {
    const canvas = canvasRef.current;
    const stage = stageRef.current;
    if (!canvas || !stage || !planner || !plan) return;
    const ratio = previewAspect(plan);
    if (!stage.clientWidth || !stage.clientHeight) return; // hidden: drawn when it has a size again
    const width = Math.max(1, Math.floor(Math.min(stage.clientWidth, stage.clientHeight / ratio)));
    const height = Math.max(1, Math.floor(width * ratio));
    const image = planner.render(plan, angle, side, width, height);
    canvas.width = image.width;
    canvas.height = image.height;
    canvas.getContext("2d")?.putImageData(image, 0, 0);
  }, [planner, plan, angle, side, stageSize]);

  const choosePicture = async (slot: PictureSlot, event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setPictureError(null);
    try {
      const picture = await readPicture(file);
      setPictures((current) => ({ ...current, [slot]: picture }));
    } catch (cause) {
      setPictureError(cause instanceof Error ? cause.message : "This picture could not be read.");
    }
  };

  // A slot keeps its spool's name only while it still has that spool's hex and TD; an edited slot is
  // named after its channel, so the 3MF never names a spool that is not loaded.
  const setSpool = (channel: SpoolChannel, patch: Partial<SpoolSet[SpoolChannel]>) =>
    setSpools((current) => {
      const next = { ...current[channel], ...patch };
      const preset = DEFAULT_SPOOLS[channel];
      const matches = next.hex.toLowerCase() === preset.hex.toLowerCase() && next.td === preset.td;
      next.name = matches ? preset.name : channel.charAt(0).toUpperCase() + channel.slice(1);
      return { ...current, name: matches && current.name === DEFAULT_SPOOLS.name ? current.name : "Custom set", [channel]: next };
    });

  // A field keeps what was typed; only text the planner accepts is committed. Anything else shows an error and goes
  // back to the committed value when the field is left.
  const commitTd = (channel: SpoolChannel, raw: string) => {
    setTdDrafts((current) => ({ ...current, [channel]: raw }));
    const value = parseDecimalInRange(raw, TD_RANGE.min, TD_RANGE.max);
    if (value !== null) setSpool(channel, { td: value });
  };
  const revertTd = (channel: SpoolChannel) => {
    if (tdFieldError(tdDrafts[channel], TD_RANGE)) setTdDrafts((current) => ({ ...current, [channel]: String(spools[channel].td) }));
  };

  const commitWidth = (raw: string) => {
    setWidthDraft(raw);
    const value = parseDecimalInRange(raw, WIDTH_RANGE.min, WIDTH_RANGE.max);
    if (value !== null) setWidthMm(value);
  };
  const revertWidth = () => {
    if (widthFieldError(widthDraft)) setWidthDraft(String(widthMm));
  };

  const widthError = widthFieldError(widthDraft);
  const tdErrors = Object.fromEntries(SPOOL_CHANNELS.map((channel) => [channel, tdFieldError(tdDrafts[channel], TD_RANGE)])) as Record<SpoolChannel, string | null>;
  const exportable = canExport({
    hasPlan: Boolean(plan),
    planInputs,
    currentInputs: planKey,
    planning,
    planError,
    exporting,
    connected: Boolean(planner),
    fieldErrors: Boolean(widthError) || SPOOL_CHANNELS.some((channel) => tdErrors[channel])
  });

  const exportPlan = async () => {
    if (!planner || !plan || !exportable) return;
    setExporting(true);
    setExportError(null);
    try {
      const bytes = await planner.write3mf(plan);
      downloadBlob(new Blob([new Uint8Array(bytes)], { type: "model/3mf" }), `${exportStem(pictures.front)}.3mf`);
    } catch (cause) {
      setExportError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setExporting(false);
    }
  };

  const viewLabel = angle === 0 ? "Front" : `${side === "left" ? "Left" : "Right"} ${angle}°`;
  const stageNote = !planner
    ? "The OpticalShift planner is not connected in this build yet."
    : !pictures.front || !pictures.tilt
      ? "Add a front picture and a tilt picture."
      : spoolProblem ?? planError ?? (planning ? (progress ? `Planning: ${progress}` : "Planning…") : null);

  return (
    <section className="os-workspace" hidden={hidden}>
      <aside className="os-left panel" aria-label="OpticalShift pictures and spools">
        <div className="panel-title">
          <Layers size={18} />
          <h2>Pictures</h2>
        </div>
        {PICTURE_SLOTS.map(({ slot, title, hint }) => {
          const picture = pictures[slot];
          return (
            <div key={slot} className="os-picture">
              <button
                className="drop-zone os-drop"
                onClick={() => inputRefs.current[slot]?.click()}
                title={picture ? `Browse to replace the ${title.toLowerCase()}` : `Browse for the ${title.toLowerCase()}`}
                data-has-image={picture ? "true" : "false"}
              >
                {picture ? <img className="os-thumb" src={picture.thumbnail} alt="" draggable={false} /> : <span className="drop-zone-icon" aria-hidden="true"><Upload size={18} /></span>}
                <span className="os-drop-copy">
                  <span className="drop-zone-title">{title}</span>
                  {picture ? (
                    <small className="drop-zone-file"><Check size={13} aria-hidden="true" /><span>{picture.name}</span></small>
                  ) : (
                    <small className="drop-zone-formats">{hint}</small>
                  )}
                </span>
              </button>
              {slot === "tiltRight" && picture ? (
                <button className="os-clear" onClick={() => setPictures((current) => ({ ...current, tiltRight: undefined }))}>Remove</button>
              ) : null}
              <input ref={(element) => { inputRefs.current[slot] = element; }} type="file" accept={imageAcceptList()} onChange={(event) => void choosePicture(slot, event)} hidden />
            </div>
          );
        })}
        {pictureError ? <p className="error-line" role="alert">{pictureError}</p> : null}

        <div className="panel-title os-section-title">
          <SlidersHorizontal size={18} />
          <h2>Spools</h2>
        </div>
        <div className="os-spools">
          {SPOOL_CHANNELS.map((channel) => (
            <div key={channel} className="os-spool">
              <span className="os-spool-head">
                <span className="os-swatch" style={{ background: spools[channel].hex }} aria-hidden="true" />
                <span className="os-spool-name">{spools[channel].name}</span>
                <small>{SLOT_ROLES[channel]}</small>
              </span>
              <HexColorInput id={`os-hex-${channel}`} label={`${spools[channel].name} hex`} value={spools[channel].hex} onChange={(hex) => setSpool(channel, { hex })} />
              <label className="os-td">
                <span>TD</span>
                <input
                  inputMode="decimal"
                  value={tdDrafts[channel]}
                  onChange={(event) => commitTd(channel, event.target.value)}
                  onBlur={() => revertTd(channel)}
                  aria-label={`${spools[channel].name} TD`}
                  aria-invalid={tdErrors[channel] ? true : undefined}
                  aria-describedby={tdErrors[channel] ? `os-td-error-${channel}` : undefined}
                  title={`Transmission distance, ${TD_RANGE.min} to ${TD_RANGE.max}`}
                />
              </label>
              {tdErrors[channel] ? <small id={`os-td-error-${channel}`} className="os-field-error" role="alert">{tdErrors[channel]}</small> : null}
            </div>
          ))}
        </div>

        <label className="os-width">
          <span className="label-row">Width (mm)</span>
          <input
            inputMode="decimal"
            value={widthDraft}
            onChange={(event) => commitWidth(event.target.value)}
            onBlur={revertWidth}
            aria-label="Print width in millimetres"
            aria-invalid={widthError ? true : undefined}
            aria-describedby={widthError ? "os-width-error" : undefined}
          />
          {widthError ? <small id="os-width-error" className="os-field-error" role="alert">{widthError}</small> : null}
          <small>{WIDTH_RANGE.min}–{WIDTH_RANGE.max} mm. The height follows the front picture.</small>
        </label>
      </aside>

      <div className="os-gutter" aria-hidden="true" />

      <section className="os-stage">
        <div className="os-view panel" ref={stageRef}>
          {plan && planner ? <canvas ref={canvasRef} className="os-canvas" aria-label={`Simulated view: ${viewLabel}`} /> : null}
          {stageNote ? <p className="os-stage-note" role="status">{stageNote}</p> : null}
        </div>
        <div className="os-view-controls panel">
          <div className="segmented" role="group" aria-label="View">
            <button className={angle === 0 ? "selected" : ""} onClick={() => setAngle(0)}>Front</button>
            <button className={angle > 0 && side === "left" ? "selected" : ""} onClick={() => { setSide("left"); if (angle === 0) setAngle(45); }}>Left</button>
            <button className={angle > 0 && side === "right" ? "selected" : ""} onClick={() => { setSide("right"); if (angle === 0) setAngle(45); }}>Right</button>
          </div>
          <label className="os-tilt">
            <span>Tilt</span>
            <input type="range" min={0} max={MAX_TILT} step={1} value={angle} onChange={(event) => setAngle(Number(event.target.value))} aria-label="Tilt angle in degrees" />
            <output>{angle}°</output>
          </label>
          <small className="os-sim-note">Simulated view, not a photo of a print.</small>
        </div>
      </section>

      <div className="os-gutter" aria-hidden="true" />

      <aside className="os-right panel" aria-label="OpticalShift print">
        <div className="panel-title">
          <Download size={18} />
          <h2>Print</h2>
        </div>
        <dl className="os-stats">
          <dt>Size</dt><dd>{plan ? `${plan.stats.widthMm.toFixed(0)} × ${plan.stats.heightMm.toFixed(0)} mm` : "—"}</dd>
          <dt>Time</dt><dd title="Print time depends on your slicer profile; the slicer shows it.">{plan?.stats.printMinutes !== undefined ? formatMinutes(plan.stats.printMinutes) : plan ? "In your slicer" : "—"}</dd>
          <dt>Filament</dt><dd>{plan?.stats.grams !== undefined ? `${plan.stats.grams.toFixed(0)} g` : "—"}</dd>
          <dt>Colour swaps</dt><dd>{plan ? plan.stats.swaps.toLocaleString() : "—"}</dd>
          <dt>Layers</dt><dd>{plan ? plan.stats.layers : "—"}</dd>
        </dl>
        {plan?.warnings.length ? (
          <ul className="os-warnings">{plan.warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul>
        ) : null}
        <button className="primary os-export" onClick={() => void exportPlan()} disabled={!exportable}>
          <Download size={16} />{exporting ? "Writing 3MF…" : "Export 3MF"}
        </button>
        {exportError ? <p className="error-line" role="alert">{exportError}</p> : null}
      </aside>
    </section>
  );
}
