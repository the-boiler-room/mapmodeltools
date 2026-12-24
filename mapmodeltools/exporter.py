"""High-level scene-to-Valve-220 .map export orchestrator and report model."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .map_writer import MapDocument, PointEntity, serialize_map
from .mesh_decompose import ConvexBrush, MeshObject, decompose_mesh_to_brushes


@dataclass
class ExportSettings:
    game: str = "kingpin"          # "kingpin" | "quake2"
    map_format: str = "valve220"   # "valve220" | "standard"
    sky: str = "sr"
    map_message: str = ""
    worldspawn_kv: Dict[str, str] = field(default_factory=dict)
    wrap_skybox: bool = False
    skybox_pad: float = 256.0
    skybox_texture: str = "common/0_sky"
    add_default_spawn: bool = False


@dataclass
class ExportReport:
    output_path: Optional[Path]
    objects_processed: int
    brushes_written: int
    faces_written: int
    phong_brushes: int
    brush_entities_written: int
    point_entities_written: int
    warnings: List[str] = field(default_factory=list)

    def summary(self) -> str:
        return (
            f"Exported {self.objects_processed} object(s) -> "
            f"{self.brushes_written} brush(es) ({self.faces_written} faces, {self.phong_brushes} phong), "
            f"{self.brush_entities_written} brush entity(s), {self.point_entities_written} point entity(s)"
            + (f", {len(self.warnings)} warning(s)" if self.warnings else "")
        )


def export_scene_to_map_text(
    meshes: Sequence[MeshObject],
    point_entities: Sequence[PointEntity] = (),
    settings: Optional[ExportSettings] = None,
) -> Tuple[str, ExportReport]:
    cfg = settings or ExportSettings()
    doc = MapDocument(
        game=cfg.game,
        map_format=cfg.map_format,
        sky=cfg.sky,
        message=cfg.map_message,
        worldspawn_kv=dict(cfg.worldspawn_kv),
        point_entities=list(point_entities),
        wrap_skybox=cfg.wrap_skybox,
        skybox_pad=cfg.skybox_pad,
        skybox_texture=cfg.skybox_texture,
        add_default_spawn=cfg.add_default_spawn,
    )

    all_warnings: List[str] = []
    next_auto_pg = 100
    grouped_brush_entities: Dict[Tuple[str, Tuple[Tuple[str, str], ...]], List[ConvexBrush]] = {}
    parent_bundled_entities: Dict[str, Tuple[str, Dict[str, str], List[ConvexBrush]]] = {}
    parent_bundle_order: List[str] = []

    total_brushes = 0
    total_faces = 0
    phong_brushes = 0

    for mesh in meshes:
        # Assign automatic unique phong group per smooth object if user didn't specify one
        if mesh.phong_group <= 0 and mesh.phong_angle > 0.0 and mesh.face_smooth and any(mesh.face_smooth):
            mesh = MeshObject(
                name=mesh.name,
                verts=mesh.verts,
                faces=mesh.faces,
                face_uvs=mesh.face_uvs,
                face_mat_indices=mesh.face_mat_indices,
                face_smooth=mesh.face_smooth,
                face_brush_ids=mesh.face_brush_ids,
                materials=mesh.materials,
                mode=mesh.mode,
                entity_class=mesh.entity_class,
                entity_kv=dict(mesh.entity_kv),
                entity_group_key=mesh.entity_group_key,
                force_detail=mesh.force_detail,
                shell_thickness=mesh.shell_thickness,
                terrain_base_pad=mesh.terrain_base_pad,
                phong_angle=mesh.phong_angle,
                phong_group=next_auto_pg,
                grid_snap=mesh.grid_snap,
                use_uvs=mesh.use_uvs,
                uv_fallback_scale=mesh.uv_fallback_scale,
                max_decomp_depth=mesh.max_decomp_depth,
                min_brush_volume=mesh.min_brush_volume,
                internal_cap_texture=mesh.internal_cap_texture,
            )
            next_auto_pg += 1

        brushes, warns = decompose_mesh_to_brushes(mesh)
        all_warnings.extend(warns)
        if not brushes:
            continue

        total_brushes += len(brushes)
        for b in brushes:
            total_faces += len(b.faces)
            if b.smooth and b.phong_angle > 0.0:
                phong_brushes += 1

        cls = (mesh.entity_class or "worldspawn").strip() or "worldspawn"
        gkey = (mesh.entity_group_key or "").strip()
        if gkey and cls != "worldspawn":
            if gkey not in parent_bundled_entities:
                parent_bundled_entities[gkey] = (cls, dict(mesh.entity_kv), list(brushes))
                parent_bundle_order.append(gkey)
            else:
                b_cls, b_kv, b_list = parent_bundled_entities[gkey]
                # Merge any extra keys without overwriting root keys
                for mk, mv in mesh.entity_kv.items():
                    b_kv.setdefault(mk, mv)
                b_list.extend(brushes)
        elif cls == "worldspawn":
            doc.world_brushes.extend(brushes)
        else:
            # Keep distinct non-world entities separate if they have unique targetname or per-object entity
            kv = dict(mesh.entity_kv)
            if cls in ("func_detail", "func_detail_illusionary", "func_detail_wall", "func_detail_fence", "func_group"):
                key = (cls, tuple(sorted(kv.items())))
                grouped_brush_entities.setdefault(key, []).extend(brushes)
            else:
                # Movers/triggers (func_door, func_rotating, trigger_*, func_wall) get their own entity!
                doc.brush_entities.append((cls, kv, brushes))

    for gkey in parent_bundle_order:
        doc.brush_entities.append(parent_bundled_entities[gkey])
    for (cls, kv_items), b_list in grouped_brush_entities.items():
        doc.brush_entities.append((cls, dict(kv_items), b_list))

    map_text, ser_warns = serialize_map(doc)
    all_warnings.extend(ser_warns)

    report = ExportReport(
        output_path=None,
        objects_processed=len(meshes),
        brushes_written=total_brushes + (6 if cfg.wrap_skybox else 0),
        faces_written=total_faces + (36 if cfg.wrap_skybox else 0),
        phong_brushes=phong_brushes,
        brush_entities_written=len(doc.brush_entities),
        point_entities_written=len(doc.point_entities),
        warnings=all_warnings,
    )
    return map_text, report


def write_map_file(
    output_path: Path,
    meshes: Sequence[MeshObject],
    point_entities: Sequence[PointEntity] = (),
    settings: Optional[ExportSettings] = None,
) -> ExportReport:
    text, report = export_scene_to_map_text(meshes, point_entities, settings)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(text, encoding="utf-8", newline="\n")
    report.output_path = output_path
    return report
