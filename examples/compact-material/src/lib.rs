//! Example plugin: a different Material tool window. It hides the texture axis fields, adds one-click
//! texture scales and keeps the last materials as clickable pictures.

use hpx_plugin::{Plugin, Value, json, map, plugin, storage, ui};

const SCALES: [(&str, f64); 4] = [("0.125", 0.125), ("0.25", 0.25), ("0.5", 0.5), ("1", 1.0)];
const RECENT: usize = 6;

#[derive(Default)]
struct CompactMaterial {
    recent: Vec<String>,
}

impl CompactMaterial {
    fn build(&self) {
        for name in ["label_axes", "axis_ux", "axis_uy", "axis_uz", "axis_vx", "axis_vy", "axis_vz", "mark", "hide_non_occluders"] {
            ui::hide(name);
        }
        ui::set("apply_nodraw", json!({ "text": "Nodraw" }));
        ui::resize(239, 248);
        ui::add("title-scale", "label", [8, 47, 110, 9], "Texture scale in one click:");
        for (i, (label, _)) in SCALES.iter().enumerate() {
            ui::add(&format!("scale-{label}"), "button", [8 + 29 * i as i32, 58, 28, 14], label);
        }
        ui::add("reset", "button", [8, 74, 115, 11], "Reset shift and rotation");
        ui::add("title-recent", "label", [8, 197, 200, 9], "Recent materials (click to use):");
        for i in 0..RECENT {
            if let Some(name) = self.recent.get(i) {
                ui::add(&format!("recent-{i}"), "material", [8 + 37 * i as i32, 208, 35, 35], name);
            }
        }
    }

    fn remember(&mut self, name: &str) {
        if name.is_empty() || self.recent.first().is_some_and(|r| r == name) {
            return;
        }
        // A click on a recent picture keeps the order: the pictures do not move under the mouse.
        if self.recent.iter().any(|r| r == name) {
            return;
        }
        self.recent.insert(0, name.to_string());
        self.recent.truncate(RECENT);
        storage::set("recent", json!(self.recent));
        for (i, name) in self.recent.iter().enumerate() {
            let id = format!("recent-{i}");
            if ui::widget_set(&id, json!({ "text": name }))["ok"] == false {
                ui::add(&id, "material", [8 + 37 * i as i32, 208, 35, 35], name);
            }
        }
    }

    fn clicked(&mut self, id: &str) {
        if let Some(label) = id.strip_prefix("scale-") {
            if let Some((_, s)) = SCALES.iter().find(|s| s.0 == label) {
                map::set_faces(json!({ "scale_x": s, "scale_y": s }));
            }
        } else if id == "reset" {
            map::set_faces(json!({ "shift_x": 0, "shift_y": 0, "rotation": 0 }));
        } else if let Some(name) = id.strip_prefix("recent-").and_then(|i| i.parse::<usize>().ok()).and_then(|i| self.recent.get(i)) {
            map::set_current_material(name);
        }
    }
}

impl Plugin for CompactMaterial {
    fn event(&mut self, event: &Value) {
        let text = event["text"].as_str().unwrap_or("");
        match event["event"].as_str().unwrap_or("") {
            "load" => {
                self.recent = storage::get("recent").as_array().into_iter().flatten().filter_map(|v| v.as_str()).map(str::to_string).collect();
            }
            "ui.ready" => {
                self.build();
                if let Some(name) = map::current_material() {
                    self.remember(&name);
                }
            }
            "material.changed" => self.remember(text),
            "ui.clicked" => self.clicked(event["id"].as_str().unwrap_or("")),
            _ => {}
        }
    }
}

plugin!(CompactMaterial);
