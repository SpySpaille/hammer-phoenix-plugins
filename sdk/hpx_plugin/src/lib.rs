//! Plugin API 1 of Hammer Phoenix (docs/PLUGINS.md). A plugin implements [`Plugin`] and names it in
//! [`plugin!`]; requests are JSON messages sent with [`call`] or the functions around it.

pub use serde_json::{Value, json};

#[link(wasm_import_module = "hpx")]
unsafe extern "C" {
    #[link_name = "call"]
    fn hpx_call(ptr: *const u8, len: usize) -> u64;
}

pub trait Plugin: Default {
    /// One event of the editor: `event["event"]` is its name.
    fn event(&mut self, event: &Value);
}

/// Declares the plugin type of the module.
#[macro_export]
macro_rules! plugin {
    ($type:ty) => {
        #[unsafe(no_mangle)]
        pub extern "C" fn hpx_event(ptr: *mut u8, len: usize) {
            thread_local!(static PLUGIN: core::cell::RefCell<$type> = Default::default());
            let event = $crate::take(ptr, len);
            PLUGIN.with(|p| $crate::Plugin::event(&mut *p.borrow_mut(), &event));
        }
    };
}

#[unsafe(no_mangle)]
pub extern "C" fn hpx_alloc(len: usize) -> *mut u8 {
    Box::into_raw(vec![0u8; len].into_boxed_slice()).cast()
}

/// The message the editor wrote into a buffer of [`hpx_alloc`].
#[doc(hidden)]
pub fn take(ptr: *mut u8, len: usize) -> Value {
    // SAFETY: the editor fills exactly the buffer it asked hpx_alloc for, and hands it over once.
    let bytes = unsafe { Box::from_raw(core::ptr::slice_from_raw_parts_mut(ptr, len)) };
    serde_json::from_slice(&bytes).unwrap_or(Value::Null)
}

/// One request: the answer has `"ok": true`, or `"ok": false` and `"error"`.
pub fn call(request: Value) -> Value {
    let bytes = request.to_string();
    // SAFETY: the editor reads the request and answers with a buffer of hpx_alloc.
    let answer = unsafe { hpx_call(bytes.as_ptr(), bytes.len()) };
    take((answer >> 32) as usize as *mut u8, answer as u32 as usize)
}

pub fn log(text: &str) {
    call(json!({ "op": "log", "text": text }));
}

/// A line in the editor's status bar, under the plugin's name.
pub fn status(text: &str) {
    call(json!({ "op": "status", "text": text }));
}

/// An entry under Tools > Plugins; choosing it sends the event `menu` with this id.
pub fn menu_add(id: &str, label: &str) {
    call(json!({ "op": "menu.add", "id": id, "label": label }));
}

/// The Material tool window. Rectangles are `[x, y, width, height]` in dialog units; control names
/// are listed in docs/PLUGINS.md.
pub mod ui {
    use super::{Value, call, json};

    pub fn set(control: &str, mut change: Value) -> Value {
        change["op"] = json!("ui.set");
        change["control"] = json!(control);
        call(change)
    }

    pub fn hide(control: &str) {
        set(control, json!({ "visible": false }));
    }

    pub fn resize(width: i32, height: i32) {
        call(json!({ "op": "ui.size", "width": width, "height": height }));
    }

    /// `kind`: label, button, checkbox, edit, or material (a clickable picture of the material `text`).
    pub fn add(id: &str, kind: &str, rect: [i32; 4], text: &str) -> Value {
        call(json!({ "op": "ui.add", "id": id, "kind": kind, "rect": rect, "text": text }))
    }

    pub fn widget_set(id: &str, mut change: Value) -> Value {
        change["op"] = json!("ui.widget_set");
        change["id"] = json!(id);
        call(change)
    }
}

/// Faces and materials (permission `map.edit`).
pub mod map {
    use super::{Value, call, json};

    /// Changes the selected faces as one undo step: any of material, shift_x, shift_y, scale_x, scale_y,
    /// rotation, lightmap.
    pub fn set_faces(mut change: Value) -> Value {
        change["op"] = json!("faces.set");
        call(change)
    }

    pub fn faces() -> Value {
        call(json!({ "op": "faces.get" }))
    }

    pub fn current_material() -> Option<String> {
        call(json!({ "op": "material.get" }))["name"].as_str().filter(|s| !s.is_empty()).map(str::to_string)
    }

    pub fn set_current_material(name: &str) {
        call(json!({ "op": "material.set", "name": name }));
    }
}

/// A small store kept between sessions.
pub mod storage {
    use super::{Value, call, json};

    pub fn get(key: &str) -> Value {
        call(json!({ "op": "storage.get", "key": key }))["value"].take()
    }

    pub fn set(key: &str, value: Value) {
        call(json!({ "op": "storage.set", "key": key, "value": value }));
    }
}
