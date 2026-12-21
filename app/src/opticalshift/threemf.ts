// 3MF writer for an OpticalShift plate (build_image_plate.write_3mf as view_plate.write calls it).
//
// One object per used tool (tool t prints from slot t + 1); a tool with no geometry gets no object and its slot
// stays in the project settings, unused. The project settings are the 5-slot Anycubic Kobra X shell
// (research/colorshift/source-settings-5slot, every slot "Anycubic PLA @Anycubic Kobra X 0.4 nozzle", 100 %
// rectilinear infill already) with the plate's overrides and the spool set's slot colours.
// Zipped with fflate at deflate level 1 and a fixed 1980-01-01 mtime, so the same plan gives the same bytes. (The Python uses zlib level 6; only the compressed
// bytes differ, every file inside is the same text.)
import { strToU8, zipSync } from "fflate";
import { placePlate, TOWER_AT } from "./bed";
import { buildPlate, mesh, overlaps, type Plate } from "./plate";
import type { PlanJson } from "./planner";
import { pyFixed, pyJsonDumps, pyRepr } from "./pyfloat";
import shellSettings from "./shell/kobraX5slotProjectSettings.json";
import { spoolColours, spoolNames } from "./spools";

const ZIP_LEVEL = 1;
const ZIP_MTIME = new Date(1980, 0, 1, 0, 0, 0, 0);
/** A plate is printed solid: the wall and stack colours assume no air inside. */
const SOLID_INFILL_DENSITY = "100%";

export const CONTENT_TYPES =
  '<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n' +
  ' <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n' +
  ' <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n' +
  ' <Default Extension="png" ContentType="image/png"/>\n' +
  ' <Default Extension="gcode" ContentType="text/x.gcode"/>\n</Types>';

// Characters XML 1.0 cannot carry at all are dropped; everything else is escaped.
const XML_INVALID = /[\u0000-\u0008\u000B\u000C\u000E-\u001F￾￿]|[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/g;

/** xml.sax.saxutils.escape(s, {'"': '&quot;'}), after dropping characters XML cannot hold. */
export function escapeXmlAttr(s: string): string {
  return s.replace(XML_INVALID, "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;");
}

export type ThreeMfFiles = Record<string, string>;

/** The 3MF's files as text (for tests and inspection), in the order the Python writes them. */
export function threeMfFiles(plate: Plate, size: [number, number], plan: PlanJson): { files: ThreeMfFiles; ox: number; oy: number } {
  const [pw, ph] = size;
  const title = escapeXmlAttr(plan.title ?? "OpticalShift view test");
  const rawNames = spoolNames(plan.spools);
  const colours = spoolColours(plan.spools);
  const names = new Map(rawNames.map((n, t) => [t, escapeXmlAttr(n)]));
  const ns =
    'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" ' +
    'xmlns:BambuStudio="http://schemas.bambulab.com/package/2021" ' +
    'xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" requiredextensions="p"';
  const tools = [...plate.parts.keys()].filter((t) => plate.parts.get(t)!.length > 0);
  if (!tools.length) throw new Error("the plate has no geometry");
  for (const t of tools) if (!names.has(t)) throw new Error(`tool ${t} has no slot name`);
  const assembly = tools.length + 1;
  const objs: string[] = [], comp: string[] = [], cfg: string[] = [];
  tools.forEach((ch, i) => {
    const oid = i + 1;
    const { v, t } = mesh(plate.parts.get(ch)!);
    const vs: string[] = [];
    for (let k = 0; k < v.length; k += 3) vs.push(`<vertex x="${pyFixed(v[k], 4)}" y="${pyFixed(v[k + 1], 4)}" z="${pyFixed(v[k + 2], 4)}"/>`);
    const ts: string[] = [];
    for (let k = 0; k < t.length; k += 3) ts.push(`<triangle v1="${t[k]}" v2="${t[k + 1]}" v3="${t[k + 2]}"/>`);
    objs.push(`<object id="${oid}" type="model"><mesh><vertices>${vs.join("")}</vertices><triangles>${ts.join("")}</triangles></mesh></object>`);
    comp.push(`<component p:path="/3D/Objects/opticalshift.model" objectid="${oid}" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>`);
    cfg.push(
      `<part id="${oid}" subtype="normal_part"><metadata key="name" value="OpticalShift ${names.get(ch)}"/>` +
        `<metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/><metadata key="source_file" value="opticalshift"/>` +
        `<metadata key="source_object_id" value="0"/><metadata key="source_volume_id" value="${ch}"/>` +
        `<metadata key="extruder" value="${ch + 1}"/></part>`
    );
  });
  const sub =
    `<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" xml:lang="en-US" ${ns}>` +
    `<metadata name="BambuStudio:3mfVersion">1</metadata><resources>${objs.join("")}</resources><build/></model>`;
  const at = placePlate(pw, ph);
  if (!at) throw new Error(`a ${pw} x ${ph} mm plate and the prime tower do not both fit the bed`);
  const [ox, oy] = at;
  const top =
    `<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" xml:lang="en-US" ${ns}>` +
    `<metadata name="Application">BambuStudio-2.0.0.3</metadata><metadata name="BambuStudio:3mfVersion">1</metadata>` +
    `<metadata name="Title">${title}</metadata><resources><object id="${assembly}" type="model"><components>${comp.join("")}</components>` +
    `</object></resources><build><item objectid="${assembly}" transform="1 0 0 0 1 0 0 0 1 ${pyRepr(ox)} ${pyRepr(oy)} 0" printable="1"/></build></model>`;
  const ms =
    `<?xml version="1.0" encoding="UTF-8"?><config><object id="${assembly}"><metadata key="name" value="${title}"/>` +
    `<metadata key="extruder" value="4"/>${cfg.join("")}</object><plate><metadata key="plater_id" value="1"/>` +
    '<metadata key="plater_name" value=""/><metadata key="locked" value="false"/>' +
    `<metadata key="filament_map_mode" value="Auto For Flush"/><metadata key="filament_maps" value="${Array(plate.parts.size).fill("1").join(" ")}"/>` +
    `<model_instance><metadata key="object_id" value="${assembly}"/><metadata key="instance_id" value="0"/>` +
    '<metadata key="identify_id" value="8"/></model_instance></plate><assemble></assemble></config>';
  const ps: Record<string, unknown> = { ...(shellSettings as Record<string, unknown>) };
  Object.assign(ps, {
    initial_layer_print_height: "0.2",
    layer_height: "0.08",
    wall_generator: "arachne",
    wall_loops: "2",
    top_shell_layers: "4",
    bottom_shell_layers: "4",
    initial_layer_line_width: "0.42",
    seam_position: "back",
    enable_support: "0",
    outer_wall_speed: "35",
    inner_wall_speed: "60",
    gap_infill_speed: "30",
    wipe_tower_x: [String(TOWER_AT[0])],
    wipe_tower_y: [String(TOWER_AT[1])]
  });
  // The shell already asks for solid infill (checked here, not changed).
  if (ps.sparse_infill_density !== SOLID_INFILL_DENSITY) throw new Error(`the shell's infill is ${String(ps.sparse_infill_density)}, not ${SOLID_INFILL_DENSITY}`);
  const slots = Array.isArray(ps.filament_colour) ? ps.filament_colour.length : colours.length;
  if (colours.length !== slots) throw new Error(`${colours.length} slot colours for a ${slots}-slot shell`);
  if (Math.max(...tools) + 1 > slots) throw new Error(`tool ${Math.max(...tools)} needs slot ${Math.max(...tools) + 1} of a ${slots}-slot shell`);
  ps.filament_colour = [...colours];
  if ("default_filament_colour" in ps) ps.default_filament_colour = [...colours];
  const rels =
    '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
    '<Relationship Target="/3D/Objects/opticalshift.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>';
  const root =
    '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
    '<Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>';
  return {
    files: {
      "[Content_Types].xml": CONTENT_TYPES,
      "_rels/.rels": root,
      "3D/3dmodel.model": top,
      "3D/_rels/3dmodel.model.rels": rels,
      "3D/Objects/opticalshift.model": sub,
      "Metadata/model_settings.config": ms,
      "Metadata/project_settings.config": pyJsonDumps(ps, 1)
    },
    ox,
    oy
  };
}

/** Build the plate and zip its 3MF (view_plate.write without the layout file). */
export function writePlate3mf(plan: PlanJson): { bytes: Uint8Array; files: ThreeMfFiles; ox: number; oy: number; plate: Plate; size: [number, number] } {
  const { plate, size } = buildPlate(plan);
  const bad = overlaps(plate);
  if (bad.length) throw new Error(`${bad.length} overlapping solid pairs`);
  const { files, ox, oy } = threeMfFiles(plate, size, plan);
  const zipInput: Record<string, Uint8Array> = {};
  for (const [name, text] of Object.entries(files)) zipInput[name] = strToU8(text);
  const bytes = zipSync(zipInput, { level: ZIP_LEVEL, mtime: ZIP_MTIME });
  return { bytes, files, ox, oy, plate, size };
}
