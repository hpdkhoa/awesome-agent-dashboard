//! Dashboard engine (Rust + wgpu: WebGPU, falls back to WebGL2).
//! Three drawing modes: 2 = flat sprite scene (the Office), 3 = space (the galaxy), 4 = 3D meshes (the town).
//! Post pass: grade, vignette, bloom from the glow layer.
use std::collections::HashMap;
use wasm_bindgen::prelude::*;



#[repr(C)] #[derive(Clone, Copy, bytemuck::Pod, bytemuck::Zeroable)]
struct Vtx { pos: [f32; 2], uv: [f32; 2], color: [f32; 4], add: [f32; 4], fx: [f32; 4], rim: [f32; 4] }
// fx: dissolve, rim probe offset u, v (uv units), blur mip level; rim: colour rgb, strength
#[repr(C)] #[derive(Clone, Copy, bytemuck::Pod, bytemuck::Zeroable)]
struct Globals { view: [f32; 4], offset: [f32; 4], misc: [f32; 4], hexo: [f32; 4], grade: [f32; 4], shock: [f32; 4], post: [f32; 4], trail: [[f32; 4]; 32],
    cam: [[f32; 4]; 4], sp: [f32; 4] }   // space mode: camera centre, forward, right, up; fov, black hole scale, galaxy turn, on

struct Draw { tex: usize, add: bool, i0: u32, n: u32, k: u8 }   // k: 0 picture, 1 space background, 2 planets, 3 stars

#[wasm_bindgen]
pub struct Engine {
    device: wgpu::Device, queue: wgpu::Queue, surface: wgpu::Surface<'static>, config: wgpu::SurfaceConfiguration,
    alpha_pipe: wgpu::RenderPipeline, add_pipe: wgpu::RenderPipeline, post_pipe: wgpu::RenderPipeline,
    space_pipe: wgpu::RenderPipeline, planet_pipe: wgpu::RenderPipeline, star_pipe: wgpu::RenderPipeline, space: Vec<f32>, bodies: Vec<f32>,
    bgl: wgpu::BindGroupLayout, sampler: wgpu::Sampler, globals: wgpu::Buffer,
    texs: Vec<(wgpu::BindGroup, [f32; 2])>, owned: HashMap<usize, wgpu::Texture>, post_bg: Option<wgpu::BindGroup>, scene_tex: Option<wgpu::TextureView>,
    vbuf: wgpu::Buffer, ibuf: wgpu::Buffer,
    backend: String,
    mode: u32, t: f32, last: f64, freeze: f32,
    post_bgl: wgpu::BindGroupLayout, glow_view: Option<wgpu::TextureView>, tex_names: HashMap<String, usize>, scene: Vec<f32>,
    m3: Mode3,
}

/// 3D mode (mode 4): meshes, instances, camera, shadow map, MSAA targets
struct Mode3 {
    meshes: Vec<(wgpu::Buffer, wgpu::Buffer, u32)>, inst: Vec<f32>, cam: Vec<f32>,
    pipe: wgpu::RenderPipeline, spipe: wgpu::RenderPipeline, fxpipe: wgpu::RenderPipeline, fx: Vec<bool>, ubuf: wgpu::Buffer, bg0: wgpu::BindGroup, bg1: wgpu::BindGroup,
    sview: wgpu::TextureView, ibuf: wgpu::Buffer, icap: usize, msaa: Option<(wgpu::TextureView, wgpu::TextureView, wgpu::TextureView, u32, u32)>,
    shadow_dirty: bool,
}
const INST: usize = 24;   // floats per instance: mesh id, model 16 (column major), tint rgb + low cut, glow, phase, cut height (0 = none)
const SHADOW: u32 = 2048;
/// floats in the 3D uniform block (mesh.wgsl U): 2 matrices, 6 vectors, 64 lamps x 2, the lamp grid head, 32 x 32 cells x 2 u32
const U3: usize = 16 * 2 + 4 * 6 + 128 * 4 + 4 + 512 * 4;

const VIEW: [f32; 2] = [1280.0, 720.0];
const MAXV: usize = 20000;

impl Engine {
    fn resize(&mut self, w: u32, h: u32) {
        self.config.width = w; self.config.height = h;
        self.surface.configure(&self.device, &self.config);
        let tex = self.device.create_texture(&wgpu::TextureDescriptor { label: Some("scene"), size: wgpu::Extent3d { width: w, height: h, depth_or_array_layers: 1 },
            mip_level_count: 1, sample_count: 1, dimension: wgpu::TextureDimension::D2, format: wgpu::TextureFormat::Rgba8Unorm,
            usage: wgpu::TextureUsages::RENDER_ATTACHMENT | wgpu::TextureUsages::TEXTURE_BINDING, view_formats: &[], texture_binding_view_dimension: None });
        let tv = tex.create_view(&Default::default());
        // glow target: the additive layer (effects, glow copies) drawn again here; the post pass blooms it
        let gtex = self.device.create_texture(&wgpu::TextureDescriptor { label: Some("glow"), size: wgpu::Extent3d { width: w, height: h, depth_or_array_layers: 1 },
            mip_level_count: 1, sample_count: 1, dimension: wgpu::TextureDimension::D2, format: wgpu::TextureFormat::Rgba8Unorm,
            usage: wgpu::TextureUsages::RENDER_ATTACHMENT | wgpu::TextureUsages::TEXTURE_BINDING, view_formats: &[], texture_binding_view_dimension: None });
        let gv = gtex.create_view(&Default::default());
        self.post_bg = Some(self.device.create_bind_group(&wgpu::BindGroupDescriptor { label: None, layout: &self.post_bgl, entries: &[
            wgpu::BindGroupEntry { binding: 0, resource: self.globals.as_entire_binding() },
            wgpu::BindGroupEntry { binding: 1, resource: wgpu::BindingResource::TextureView(&tv) },
            wgpu::BindGroupEntry { binding: 2, resource: wgpu::BindingResource::Sampler(&self.sampler) },
            wgpu::BindGroupEntry { binding: 3, resource: wgpu::BindingResource::TextureView(&gv) }] }));
        self.scene_tex = Some(tv); self.glow_view = Some(gv);
    }

    fn quad(v: &mut Vec<Vtx>, ix: &mut Vec<u32>, c: [f32; 2], hw: f32, hh: f32, rot: f32, uv: [f32; 4], color: [f32; 4]) {
        let (s, co) = rot.sin_cos(); let b = v.len() as u32;
        for (dx, dy, u, w) in [(-hw, -hh, uv[0], uv[1]), (hw, -hh, uv[2], uv[1]), (hw, hh, uv[2], uv[3]), (-hw, hh, uv[0], uv[3])] {
            v.push(Vtx { pos: [c[0] + co * dx - s * dy, c[1] + s * dx + co * dy], uv: [u, w], color, add: [0.0; 4], fx: [0.0; 4], rim: [0.0; 4] });
        }
        ix.extend_from_slice(&[b, b + 1, b + 2, b, b + 2, b + 3]);
    }

    fn frame3(&mut self, w: u32, h: u32) {
        let dev = &self.device;
        // MSAA targets at the canvas size (made when the 3D mode first draws or the size changes)
        let need = match &self.m3.msaa { Some((_, _, _, mw, mh)) => *mw != w || *mh != h, None => true };
        if need {
            let mk = |fmt: wgpu::TextureFormat| dev.create_texture(&wgpu::TextureDescriptor { label: None, size: wgpu::Extent3d { width: w, height: h, depth_or_array_layers: 1 },
                mip_level_count: 1, sample_count: 4, dimension: wgpu::TextureDimension::D2, format: fmt, usage: wgpu::TextureUsages::RENDER_ATTACHMENT, view_formats: &[],
                texture_binding_view_dimension: None }).create_view(&Default::default());
            self.m3.msaa = Some((mk(wgpu::TextureFormat::Rgba8Unorm), mk(wgpu::TextureFormat::Rgba8Unorm), mk(wgpu::TextureFormat::Depth24Plus), w, h));
        }
        // uniforms: the camera block from JS, padded to the struct size
        let mut u = self.m3.cam.clone(); u.resize(U3, 0.0);
        u[32 + 3] = self.t;
        self.queue.write_buffer(&self.m3.ubuf, 0, bytemuck::cast_slice(&u));
        let inst = std::mem::take(&mut self.m3.inst);
        let n = inst.len() / INST;
        if n > self.m3.icap {
            self.m3.icap = n.next_power_of_two();
            self.m3.ibuf = self.device.create_buffer(&wgpu::BufferDescriptor { label: Some("m3inst"), size: (self.m3.icap * INST * 4) as u64,
                usage: wgpu::BufferUsages::VERTEX | wgpu::BufferUsages::COPY_DST, mapped_at_creation: false });
        }
        if n > 0 { self.queue.write_buffer(&self.m3.ibuf, 0, bytemuck::cast_slice(&inst[..n * INST])); }
        // runs of instances that share a mesh
        let mut runs: Vec<(usize, u32, u32)> = vec![];
        for k in 0..n { let m = inst[k * INST] as usize; match runs.last_mut() { Some(r) if r.0 == m && r.1 + r.2 == k as u32 => r.2 += 1, _ => runs.push((m, k as u32, 1)) } }
        self.m3.inst = inst;
        // globals for the post pass: the whole canvas, bloom from the glow layer, a light vignette
        let mut g = Globals { view: [w as f32, h as f32, 1.0, 0.0], offset: [0.0, 0.0, w as f32, h as f32], misc: [self.t, 0.0, 0.0, 0.0], hexo: [0.0; 4],
            grade: [0.0, 0.04, 0.16, 1.04], shock: [0.0; 4], post: [0.0, 1.0, 0.0, 0.0], trail: [[0.0; 4]; 32], cam: [[0.0; 4]; 4], sp: [0.0; 4] };
        g.misc[1] = 0.0;
        self.queue.write_buffer(&self.globals, 0, bytemuck::bytes_of(&g));
        let frame = match self.surface.get_current_texture() {
            wgpu::CurrentSurfaceTexture::Success(f) | wgpu::CurrentSurfaceTexture::Suboptimal(f) => f,
            other => { web_sys::console::log_1(&format!("m3 surface: {:?}", std::mem::discriminant(&other)).into()); self.surface.configure(&self.device, &self.config); return; }
        };
        let view = frame.texture.create_view(&Default::default());
        let mut enc = self.device.create_command_encoder(&Default::default());
        let draw_runs = |pass: &mut wgpu::RenderPass, meshes: &Vec<(wgpu::Buffer, wgpu::Buffer, u32)>, ibuf: &wgpu::Buffer, fxs: &Vec<bool>, fx: bool| {
            pass.set_vertex_buffer(1, ibuf.slice(..));
            for (m, k0, c) in &runs { if fxs.get(*m).copied().unwrap_or(false) != fx { continue; } if let Some((vb, ib, ni)) = meshes.get(*m) {
                pass.set_vertex_buffer(0, vb.slice(..)); pass.set_index_buffer(ib.slice(..), wgpu::IndexFormat::Uint32);
                pass.draw_indexed(0..*ni, 0, *k0..*k0 + *c);
            } }
        };
        {   // sun shadow map (every frame: cars, robots and rides move)
            let mut pass = enc.begin_render_pass(&wgpu::RenderPassDescriptor { label: Some("shadow"), color_attachments: &[],
                depth_stencil_attachment: Some(wgpu::RenderPassDepthStencilAttachment { view: &self.m3.sview, depth_ops: Some(wgpu::Operations { load: wgpu::LoadOp::Clear(1.0), store: wgpu::StoreOp::Store }), stencil_ops: None }),
                ..Default::default() });
            if n > 0 { pass.set_pipeline(&self.m3.spipe); pass.set_bind_group(0, &self.m3.bg0, &[]); draw_runs(&mut pass, &self.m3.meshes, &self.m3.ibuf, &self.m3.fx, false); }
        }
        {   // the town: colour + glow, 4x MSAA, resolved into the scene and glow targets the post pass reads
            let (mc, mg, md, _, _) = self.m3.msaa.as_ref().unwrap();
            let st = self.scene_tex.as_ref().unwrap(); let gv = self.glow_view.as_ref().unwrap();
            let fogc = if self.m3.cam.len() > 32 + 4 * 5 + 3 { [(self.m3.cam[52] as f64).powf(1.0 / 2.2), (self.m3.cam[53] as f64).powf(1.0 / 2.2), (self.m3.cam[54] as f64).powf(1.0 / 2.2)] } else { [0.9, 0.85, 0.75] };
            let clear = wgpu::Color { r: fogc[0], g: fogc[1], b: fogc[2], a: 1.0 };
            let mut pass = enc.begin_render_pass(&wgpu::RenderPassDescriptor { label: Some("town"),
                color_attachments: &[Some(wgpu::RenderPassColorAttachment { view: mc, depth_slice: None, resolve_target: Some(st), ops: wgpu::Operations { load: wgpu::LoadOp::Clear(clear), store: wgpu::StoreOp::Discard } }),
                    Some(wgpu::RenderPassColorAttachment { view: mg, depth_slice: None, resolve_target: Some(gv), ops: wgpu::Operations { load: wgpu::LoadOp::Clear(wgpu::Color::BLACK), store: wgpu::StoreOp::Discard } })],
                depth_stencil_attachment: Some(wgpu::RenderPassDepthStencilAttachment { view: md, depth_ops: Some(wgpu::Operations { load: wgpu::LoadOp::Clear(1.0), store: wgpu::StoreOp::Discard }), stencil_ops: None }),
                ..Default::default() });
            if n > 0 { pass.set_pipeline(&self.m3.pipe); pass.set_bind_group(0, &self.m3.bg0, &[]); pass.set_bind_group(1, &self.m3.bg1, &[]); draw_runs(&mut pass, &self.m3.meshes, &self.m3.ibuf, &self.m3.fx, false);
                if self.m3.fx.iter().any(|f| *f) { pass.set_pipeline(&self.m3.fxpipe); draw_runs(&mut pass, &self.m3.meshes, &self.m3.ibuf, &self.m3.fx, true); } }
        }
        {
            let mut pass = enc.begin_render_pass(&wgpu::RenderPassDescriptor { label: None,
                color_attachments: &[Some(wgpu::RenderPassColorAttachment { view: &view, depth_slice: None, resolve_target: None,
                    ops: wgpu::Operations { load: wgpu::LoadOp::Clear(wgpu::Color::BLACK), store: wgpu::StoreOp::Store } })], ..Default::default() });
            pass.set_pipeline(&self.post_pipe); pass.set_bind_group(0, self.post_bg.as_ref().unwrap(), &[]); pass.draw(0..3, 0..1);
        }
        self.queue.submit([enc.finish()]);
        self.queue.present(frame);
    }
}

#[wasm_bindgen]
impl Engine {
    pub fn backend(&self) -> String { self.backend.clone() }
    /// office scene: flat sprite list, 11 floats each: tex, cx, cy, half w, half h, rot, r, g, b, a, add (0/1); logical 1280 x 720
    pub fn set_sprites(&mut self, data: Vec<f32>) { self.scene = data; }
    /// space mode (mode 3, the Office galaxy feeling, the owner 2026-12-17: "upgrade our engine to have the same effect and
    /// feature to support at least this galaxy feeling"): the camera for the space pass, 16 floats: centre xyz, forward xyz,
    /// right xyz, up xyz, fov (tan of half the height), black hole scale, galaxy turn (rad), on (0 or 1)
    pub fn set_space(&mut self, data: Vec<f32>) { if self.texs.is_empty() { self.add_texture(1, 1, vec![0, 0, 0, 0]); } self.space = data; }
    /// space mode bodies, 16 floats each, drawn in the order given (far first), in canvas pixels: type (0 planet, 1 star),
    /// kind (planet 0..10, star 0 white, 1 pulsar, 2 nursery, 3 remnant, 4 binary, 5 white dwarf, 6 yellow), centre x, y,
    /// half size, Q (half size / radius, planets), light xyz (view space), glow, fade, seed, beam axis xyz (pulsar), -
    pub fn set_bodies(&mut self, data: Vec<f32>) { self.bodies = data; }
    pub fn time(&self) -> f32 { self.t }
    /// 3D mode: add a mesh (vertices 24 bytes each: pos f32 x3, normal snorm8 x4, colour unorm8 x4, params unorm8 x4;
    /// indices u32); returns its id
    pub fn add_mesh(&mut self, verts: Vec<u8>, idx: Vec<u32>) -> usize {
        use wgpu::util::DeviceExt;
        let vb = self.device.create_buffer_init(&wgpu::util::BufferInitDescriptor { label: Some("m3v"), contents: &verts, usage: wgpu::BufferUsages::VERTEX });
        let ib = self.device.create_buffer_init(&wgpu::util::BufferInitDescriptor { label: Some("m3i"), contents: bytemuck::cast_slice(&idx), usage: wgpu::BufferUsages::INDEX });
        self.m3.meshes.push((vb, ib, idx.len() as u32)); self.m3.fx.push(false); self.m3.shadow_dirty = true; self.m3.meshes.len() - 1
    }
    /// 3D mode: a see-through mesh of light (a shield, a beam): the same vertex layout, drawn after the solid meshes and
    /// added onto them (no depth write, no shadow); mesh.wgsl fs_fx. The owner, 2026-12-24: "I want a void shield"
    pub fn add_mesh_fx(&mut self, verts: Vec<u8>, idx: Vec<u32>) -> usize { let i = self.add_mesh(verts, idx); self.m3.fx[i] = true; i }
    /// 3D mode camera and light (mesh.wgsl struct U): view-projection 16, sun view-projection 16, eye xyz + time,
    /// sun direction + night, sun colour + shadow strength, sky ambient + exposure, ground ambient + fog density,
    /// fog colour + light count, then 64 lights (position + radius, colour + intensity; pad to 512 floats), then the lamp
    /// grid: x0, y0, cell size, cells per side, and 32 x 32 cells of 8 lamp indices as bytes (2 u32 each, sent as f32 bits)
    pub fn set_cam3(&mut self, data: Vec<f32>) { self.m3.cam = data; }
    /// 3D mode instances, 24 floats each, grouped by mesh: mesh id, model matrix 16 (column major), tint rgb + low cut (tint.a), glow, phase, cut height (0 = none)
    pub fn set_inst3(&mut self, data: Vec<f32>) { self.m3.inst = data; }
    pub fn set_mode(&mut self, m: u32) { self.mode = m; }
    /// asset loader: a texture with a name (the file name); returns its index
    pub fn add_texture_named(&mut self, name: String, w: u32, h: u32, data: Vec<u8>) -> usize {
        let i = self.add_texture(w, h, data); self.tex_names.insert(name, i); i
    }
    pub fn tex_id(&self, name: String) -> i32 { self.tex_names.get(&name).map(|i| *i as i32).unwrap_or(-1) }
    /// add an RGBA texture (straight alpha); premultiplied and mip-mapped here
    pub fn add_texture(&mut self, w: u32, h: u32, mut data: Vec<u8>) -> usize {
        for px in data.chunks_exact_mut(4) { let a = px[3] as u32; for c in 0..3 { px[c] = ((px[c] as u32 * a + 127) / 255) as u8; } }
        let levels = 32 - w.max(h).leading_zeros();
        let tex = self.device.create_texture(&wgpu::TextureDescriptor { label: None, size: wgpu::Extent3d { width: w, height: h, depth_or_array_layers: 1 },
            mip_level_count: levels, sample_count: 1, dimension: wgpu::TextureDimension::D2, format: wgpu::TextureFormat::Rgba8Unorm,
            usage: wgpu::TextureUsages::TEXTURE_BINDING | wgpu::TextureUsages::COPY_DST, view_formats: &[], texture_binding_view_dimension: None });
        let (mut cw, mut ch, mut cur) = (w, h, data);
        for lv in 0..levels {
            self.queue.write_texture(wgpu::TexelCopyTextureInfo { texture: &tex, mip_level: lv, origin: wgpu::Origin3d::ZERO, aspect: wgpu::TextureAspect::All },
                &cur, wgpu::TexelCopyBufferLayout { offset: 0, bytes_per_row: Some(4 * cw), rows_per_image: Some(ch) },
                wgpu::Extent3d { width: cw, height: ch, depth_or_array_layers: 1 });
            if lv + 1 == levels { break; }
            let (nw, nh) = ((cw / 2).max(1), (ch / 2).max(1));
            let mut nx = vec![0u8; (nw * nh * 4) as usize];
            for y in 0..nh { for x in 0..nw { for c in 0..4 {
                let mut s = 0u32;
                for (ox, oy) in [(0, 0), (1, 0), (0, 1), (1, 1)] {
                    let sx = (x * 2 + ox).min(cw - 1); let sy = (y * 2 + oy).min(ch - 1);
                    s += cur[((sy * cw + sx) * 4 + c) as usize] as u32;
                }
                nx[((y * nw + x) * 4 + c) as usize] = ((s + 2) / 4) as u8;
            } } }
            cur = nx; cw = nw; ch = nh;
        }
        let tv = tex.create_view(&Default::default());
        let bg = self.device.create_bind_group(&wgpu::BindGroupDescriptor { label: None, layout: &self.bgl, entries: &[
            wgpu::BindGroupEntry { binding: 0, resource: self.globals.as_entire_binding() },
            wgpu::BindGroupEntry { binding: 1, resource: wgpu::BindingResource::TextureView(&tv) },
            wgpu::BindGroupEntry { binding: 2, resource: wgpu::BindingResource::Sampler(&self.sampler) }] });
        self.texs.push((bg, [w as f32, h as f32]));
        self.texs.len() - 1
    }

    /// change a texture in place (the town ground, redrawn on each turn, drag or zoom): the old one is dropped, the index
    /// stays; one mip level, so a frequent upload costs only the copy (the owner, 2026-12-16: "B. Our engine, add texture
    /// update to it")
    pub fn update_texture(&mut self, id: usize, w: u32, h: u32, mut data: Vec<u8>) {
        if id >= self.texs.len() || w == 0 || h == 0 { return; }
        for px in data.chunks_exact_mut(4) { let a = px[3] as u32; for c in 0..3 { px[c] = ((px[c] as u32 * a + 127) / 255) as u8; } }
        let tex = self.device.create_texture(&wgpu::TextureDescriptor { label: None, size: wgpu::Extent3d { width: w, height: h, depth_or_array_layers: 1 },
            mip_level_count: 1, sample_count: 1, dimension: wgpu::TextureDimension::D2, format: wgpu::TextureFormat::Rgba8Unorm,
            usage: wgpu::TextureUsages::TEXTURE_BINDING | wgpu::TextureUsages::COPY_DST, view_formats: &[], texture_binding_view_dimension: None });
        self.queue.write_texture(wgpu::TexelCopyTextureInfo { texture: &tex, mip_level: 0, origin: wgpu::Origin3d::ZERO, aspect: wgpu::TextureAspect::All },
            &data, wgpu::TexelCopyBufferLayout { offset: 0, bytes_per_row: Some(4 * w), rows_per_image: Some(h) },
            wgpu::Extent3d { width: w, height: h, depth_or_array_layers: 1 });
        let tv = tex.create_view(&Default::default());
        let bg = self.device.create_bind_group(&wgpu::BindGroupDescriptor { label: None, layout: &self.bgl, entries: &[
            wgpu::BindGroupEntry { binding: 0, resource: self.globals.as_entire_binding() },
            wgpu::BindGroupEntry { binding: 1, resource: wgpu::BindingResource::TextureView(&tv) },
            wgpu::BindGroupEntry { binding: 2, resource: wgpu::BindingResource::Sampler(&self.sampler) }] });
        self.texs[id] = (bg, [w as f32, h as f32]);
        // the old copy goes at once: its GPU memory must not wait for a garbage collection
        if let Some(old) = self.owned.insert(id, tex) { old.destroy(); }
    }
    /// free a texture's GPU memory; its index stays and draws nothing (a 1 x 1 clear texel)
    pub fn free_texture(&mut self, id: usize) { self.update_texture(id, 1, 1, vec![0, 0, 0, 0]); }

    pub fn frame(&mut self, now_ms: f64, w: u32, h: u32) {
        let w = w.max(1); let h = h.max(1);
        if w != self.config.width || h != self.config.height || self.scene_tex.is_none() { self.resize(w, h); }
        let mut dt = if self.last == 0.0 { 0.0 } else { ((now_ms - self.last) / 1000.0) as f32 };
        self.last = now_ms; dt = dt.min(0.05);
        if self.freeze >= 0.0 { dt = if self.t < self.freeze { (self.freeze - self.t).min(1.0 / 60.0) } else { 0.0 }; }
        self.t += dt;

        if self.mode == 4 { self.frame3(w, h); return; }
        let mut v: Vec<Vtx> = Vec::with_capacity(4096); let mut ix: Vec<u32> = Vec::with_capacity(12000);
        let mut draws: Vec<Draw> = vec![];
        let cut = |draws: &mut Vec<Draw>, ix: &Vec<u32>, tex: usize, add: bool| {
            let n = ix.len() as u32; let i0 = draws.last().map(|d| d.i0 + d.n).unwrap_or(0);
            if n > i0 { draws.push(Draw { tex, add, i0, n: n - i0, k: 0 }); }
        };
        let full = [0.0, 0.0, 1.0, 1.0];

        if self.mode == 3 {
            // space: the background pass, then the bodies as shaded quads (same vertex layout, their own shaders)
            if self.space.len() >= 16 && self.space[15] > 0.5 { let i0 = ix.len() as u32; draws.push(Draw { tex: 0, add: false, i0, n: 0, k: 1 }); }
            let bd = std::mem::take(&mut self.bodies);
            let mut cur: Option<u8> = None; let mut start = ix.len() as u32;
            for b in bd.chunks_exact(16) {
                let k = if b[0] > 0.5 { 3u8 } else { 2u8 };
                if cur != Some(k) { if let Some(c) = cur { let n = ix.len() as u32; if n > start { draws.push(Draw { tex: 0, add: false, i0: start, n: n - start, k: c }); } } cur = Some(k); start = ix.len() as u32; }
                let (cx, cy, h) = (b[2], b[3], b[4]); let base = v.len() as u32;
                for (dx, dy, u, w) in [(-h, -h, -1.0, 1.0), (h, -h, 1.0, 1.0), (h, h, 1.0, -1.0), (-h, h, -1.0, -1.0)] {
                    v.push(Vtx { pos: [cx + dx, cy + dy], uv: [u, w], color: [b[6], b[7], b[8], b[9]], add: [b[1], b[11], b[10], b[5]], fx: [b[12], b[13], b[14], b[0]], rim: [0.0; 4] });
                }
                ix.extend_from_slice(&[base, base + 1, base + 2, base, base + 2, base + 3]);
            }
            if let Some(c) = cur { let n = ix.len() as u32; if n > start { draws.push(Draw { tex: 0, add: false, i0: start, n: n - start, k: c }); } }
            self.bodies = bd;
        } else if self.mode == 2 {
            let sc = std::mem::take(&mut self.scene);
            let mut cur: Option<(usize, bool)> = None;
            for s in sc.chunks_exact(11) {
                let key = (s[0] as usize, s[10] > 0.5);
                if let Some(k) = cur { if k != key { cut(&mut draws, &ix, k.0, k.1); } }
                cur = Some(key);
                let a = s[9]; let c = if key.1 { [s[6] * a, s[7] * a, s[8] * a, 0.0] } else { [s[6], s[7], s[8], a] };
                Engine::quad(&mut v, &mut ix, [s[1], s[2]], s[3], s[4], s[5], full, c);
            }
            if let Some(k) = cur { cut(&mut draws, &ix, k.0, k.1); }
            self.scene = sc;
        }

        let nv = v.len().min(MAXV); let ni = ix.len();
        self.queue.write_buffer(&self.vbuf, 0, bytemuck::cast_slice(&v[..nv]));
        self.queue.write_buffer(&self.ibuf, 0, bytemuck::cast_slice(&ix[..ni.min(MAXV * 3)]));
        let scale = (w as f32 / VIEW[0]).min(h as f32 / VIEW[1]);
        let off = [(w as f32 - VIEW[0] * scale) / 2.0, (h as f32 - VIEW[1] * scale) / 2.0];
        let mut g = Globals { view: [VIEW[0], VIEW[1], scale, 0.0], offset: [off[0], off[1], w as f32, h as f32],
            misc: [self.t, 0.0, 0.0, 0.0], hexo: [0.0; 4], grade: [0.03, 0.06, 0.45, 1.0],
            shock: [0.0; 4], post: [0.0; 4], trail: [[0.0; 4]; 32], cam: [[0.0; 4]; 4], sp: [0.0; 4] };
        if self.mode == 2 { g.grade = [0.03, 0.06, 0.28, 1.08]; g.post = [0.0, 1.0, 0.0, 0.0]; }
        if self.mode == 3 {
            // the whole canvas, no letterbox; a light vignette only
            g.view = [w as f32, h as f32, 1.0, 0.0]; g.offset = [0.0, 0.0, w as f32, h as f32]; g.grade = [0.0, 0.0, 0.18, 1.0]; g.post = [0.0; 4]; g.misc[1] = 0.0;
            if self.space.len() >= 16 { let s = &self.space; g.cam = [[s[0], s[1], s[2], 0.0], [s[3], s[4], s[5], 0.0], [s[6], s[7], s[8], 0.0], [s[9], s[10], s[11], 0.0]]; g.sp = [s[12], s[13], s[14], s[15]]; }
        }
        self.queue.write_buffer(&self.globals, 0, bytemuck::bytes_of(&g));

        let frame = match self.surface.get_current_texture() {
            wgpu::CurrentSurfaceTexture::Success(f) | wgpu::CurrentSurfaceTexture::Suboptimal(f) => f,
            _ => { self.surface.configure(&self.device, &self.config); return; }
        };
        let view = frame.texture.create_view(&Default::default());
        let mut enc = self.device.create_command_encoder(&Default::default());
        let clear = wgpu::Color { r: 0.05, g: 0.05, b: 0.06, a: 1.0 };
        {
            let st = self.scene_tex.as_ref().unwrap();
            let mut pass = enc.begin_render_pass(&wgpu::RenderPassDescriptor { label: None,
                color_attachments: &[Some(wgpu::RenderPassColorAttachment { view: st, depth_slice: None, resolve_target: None,
                    ops: wgpu::Operations { load: wgpu::LoadOp::Clear(clear), store: wgpu::StoreOp::Store } })], ..Default::default() });
            pass.set_vertex_buffer(0, self.vbuf.slice(..)); pass.set_index_buffer(self.ibuf.slice(..), wgpu::IndexFormat::Uint32);
            for d in &draws {
                if (d.i0 + d.n) as usize > MAXV * 3 { break; }
                if d.k == 1 { pass.set_pipeline(&self.space_pipe); pass.set_bind_group(0, &self.texs[0].0, &[]); pass.draw(0..3, 0..1); continue; }
                pass.set_pipeline(match d.k { 2 => &self.planet_pipe, 3 => &self.star_pipe, _ => if d.add { &self.add_pipe } else { &self.alpha_pipe } });
                pass.set_bind_group(0, &self.texs[d.tex].0, &[]);
                pass.draw_indexed(d.i0..d.i0 + d.n, 0, 0..1);
            }
        }
        {
            let gv = self.glow_view.as_ref().unwrap();
            let mut pass = enc.begin_render_pass(&wgpu::RenderPassDescriptor { label: None,
                color_attachments: &[Some(wgpu::RenderPassColorAttachment { view: gv, depth_slice: None, resolve_target: None,
                    ops: wgpu::Operations { load: wgpu::LoadOp::Clear(wgpu::Color::BLACK), store: wgpu::StoreOp::Store } })], ..Default::default() });
            if self.mode == 2 {
                pass.set_vertex_buffer(0, self.vbuf.slice(..)); pass.set_index_buffer(self.ibuf.slice(..), wgpu::IndexFormat::Uint32);
                pass.set_pipeline(&self.add_pipe);
                for d in draws.iter().filter(|d| d.add) {
                    if (d.i0 + d.n) as usize > MAXV * 3 { break; }
                    pass.set_bind_group(0, &self.texs[d.tex].0, &[]);
                    pass.draw_indexed(d.i0..d.i0 + d.n, 0, 0..1);
                }
            }
        }
        {
            let mut pass = enc.begin_render_pass(&wgpu::RenderPassDescriptor { label: None,
                color_attachments: &[Some(wgpu::RenderPassColorAttachment { view: &view, depth_slice: None, resolve_target: None,
                    ops: wgpu::Operations { load: wgpu::LoadOp::Clear(clear), store: wgpu::StoreOp::Store } })], ..Default::default() });
            pass.set_pipeline(&self.post_pipe); pass.set_bind_group(0, self.post_bg.as_ref().unwrap(), &[]); pass.draw(0..3, 0..1);
        }
        self.queue.submit([enc.finish()]);
        self.queue.present(frame);
    }
}

fn param(name: &str) -> Option<String> {
    let s = web_sys::window()?.location().search().ok()?;
    web_sys::UrlSearchParams::new_with_str(&s).ok()?.get(name)
}
fn js(e: impl std::fmt::Display) -> JsValue { JsValue::from_str(&e.to_string()) }

#[wasm_bindgen]
pub async fn start(canvas: web_sys::HtmlCanvasElement) -> Result<Engine, JsValue> {
    let force_gl = param("gl").is_some();
    let mut idesc = wgpu::InstanceDescriptor::new_without_display_handle();
    idesc.backends = if force_gl { wgpu::Backends::GL } else { wgpu::Backends::BROWSER_WEBGPU | wgpu::Backends::GL };
    let instance = wgpu::util::new_instance_with_webgpu_detection(idesc).await;
    let (cw, ch) = (canvas.width().max(1), canvas.height().max(1));
    let surface = instance.create_surface(wgpu::SurfaceTarget::Canvas(canvas)).map_err(js)?;
    let adapter = instance.request_adapter(&wgpu::RequestAdapterOptions { power_preference: wgpu::PowerPreference::HighPerformance,
        compatible_surface: Some(&surface), force_fallback_adapter: false, apply_limit_buckets: false }).await.map_err(js)?;
    let info = adapter.get_info();
    let limits = if info.backend == wgpu::Backend::BrowserWebGpu { wgpu::Limits::downlevel_defaults() } else { wgpu::Limits::downlevel_webgl2_defaults() }.using_resolution(adapter.limits());
    let (device, queue) = adapter.request_device(&wgpu::DeviceDescriptor { required_limits: limits, ..Default::default() }).await.map_err(js)?;
    let mut config = surface.get_default_config(&adapter, cw, ch).ok_or_else(|| js("no surface config"))?;
    let caps = surface.get_capabilities(&adapter);
    if let Some(f) = caps.formats.iter().find(|f| f.remove_srgb_suffix() == **f) { config.format = *f; }
    config.present_mode = wgpu::PresentMode::Fifo;
    surface.configure(&device, &config);
    device.on_uncaptured_error(std::sync::Arc::new(|e: wgpu::Error| web_sys::console::error_1(&format!("wgpu: {e}").into())));

    let module = device.create_shader_module(wgpu::ShaderModuleDescriptor { label: None, source: wgpu::ShaderSource::Wgsl(include_str!("poc.wgsl").into()) });
    let globals = device.create_buffer(&wgpu::BufferDescriptor { label: None, size: std::mem::size_of::<Globals>() as u64,
        usage: wgpu::BufferUsages::UNIFORM | wgpu::BufferUsages::COPY_DST, mapped_at_creation: false });
    let sampler = device.create_sampler(&wgpu::SamplerDescriptor { mag_filter: wgpu::FilterMode::Linear, min_filter: wgpu::FilterMode::Linear,
        mipmap_filter: wgpu::MipmapFilterMode::Linear, address_mode_u: wgpu::AddressMode::ClampToEdge, address_mode_v: wgpu::AddressMode::ClampToEdge, ..Default::default() });
    let vis = wgpu::ShaderStages::VERTEX_FRAGMENT;
    let bgl = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor { label: None, entries: &[
        wgpu::BindGroupLayoutEntry { binding: 0, visibility: vis, count: None, ty: wgpu::BindingType::Buffer { ty: wgpu::BufferBindingType::Uniform, has_dynamic_offset: false, min_binding_size: None } },
        wgpu::BindGroupLayoutEntry { binding: 1, visibility: vis, count: None, ty: wgpu::BindingType::Texture { sample_type: wgpu::TextureSampleType::Float { filterable: true }, view_dimension: wgpu::TextureViewDimension::D2, multisampled: false } },
        wgpu::BindGroupLayoutEntry { binding: 2, visibility: vis, count: None, ty: wgpu::BindingType::Sampler(wgpu::SamplerBindingType::Filtering) }] });
    let layout = device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor { label: None, bind_group_layouts: &[Some(&bgl)], immediate_size: 0 });
    let post_bgl = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor { label: None, entries: &[
        wgpu::BindGroupLayoutEntry { binding: 0, visibility: vis, count: None, ty: wgpu::BindingType::Buffer { ty: wgpu::BufferBindingType::Uniform, has_dynamic_offset: false, min_binding_size: None } },
        wgpu::BindGroupLayoutEntry { binding: 1, visibility: vis, count: None, ty: wgpu::BindingType::Texture { sample_type: wgpu::TextureSampleType::Float { filterable: true }, view_dimension: wgpu::TextureViewDimension::D2, multisampled: false } },
        wgpu::BindGroupLayoutEntry { binding: 2, visibility: vis, count: None, ty: wgpu::BindingType::Sampler(wgpu::SamplerBindingType::Filtering) },
        wgpu::BindGroupLayoutEntry { binding: 3, visibility: vis, count: None, ty: wgpu::BindingType::Texture { sample_type: wgpu::TextureSampleType::Float { filterable: true }, view_dimension: wgpu::TextureViewDimension::D2, multisampled: false } }] });
    let post_layout = device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor { label: None, bind_group_layouts: &[Some(&post_bgl)], immediate_size: 0 });
    let premul = wgpu::BlendState::PREMULTIPLIED_ALPHA_BLENDING;
    let add = wgpu::BlendState { color: wgpu::BlendComponent { src_factor: wgpu::BlendFactor::One, dst_factor: wgpu::BlendFactor::One, operation: wgpu::BlendOperation::Add },
        alpha: wgpu::BlendComponent { src_factor: wgpu::BlendFactor::Zero, dst_factor: wgpu::BlendFactor::One, operation: wgpu::BlendOperation::Add } };
    let vattrs = wgpu::vertex_attr_array![0 => Float32x2, 1 => Float32x2, 2 => Float32x4, 3 => Float32x4, 4 => Float32x4, 5 => Float32x4];
    let pipe = |vs: &str, fs: &str, bufs: &[wgpu::VertexBufferLayout], fmt: wgpu::TextureFormat, blend: wgpu::BlendState, layout: &wgpu::PipelineLayout| {
        device.create_render_pipeline(&wgpu::RenderPipelineDescriptor { label: None, layout: Some(layout),
            vertex: wgpu::VertexState { module: &module, entry_point: Some(vs), compilation_options: Default::default(), buffers: &bufs.iter().cloned().map(Some).collect::<Vec<_>>() },
            primitive: Default::default(), depth_stencil: None, multisample: Default::default(),
            fragment: Some(wgpu::FragmentState { module: &module, entry_point: Some(fs), compilation_options: Default::default(),
                targets: &[Some(wgpu::ColorTargetState { format: fmt, blend: Some(blend), write_mask: wgpu::ColorWrites::ALL })] }),
            multiview_mask: None, cache: None })
    };
    let vl = [wgpu::VertexBufferLayout { array_stride: std::mem::size_of::<Vtx>() as u64, step_mode: wgpu::VertexStepMode::Vertex, attributes: &vattrs }];
    let alpha_pipe = pipe("vs_sprite", "fs_sprite", &vl, wgpu::TextureFormat::Rgba8Unorm, premul, &layout);
    let add_pipe = pipe("vs_sprite", "fs_sprite", &vl, wgpu::TextureFormat::Rgba8Unorm, add, &layout);
    let post_pipe = pipe("vs_full", "fs_post", &[], config.format, wgpu::BlendState::REPLACE, &post_layout);
    // space mode: its own shader module (space.wgsl), the same bind group and vertex layout
    let smod = device.create_shader_module(wgpu::ShaderModuleDescriptor { label: Some("space"), source: wgpu::ShaderSource::Wgsl(include_str!("space.wgsl").into()) });
    let spipe = |vs: &str, fs: &str, bufs: &[wgpu::VertexBufferLayout], blend: wgpu::BlendState| {
        device.create_render_pipeline(&wgpu::RenderPipelineDescriptor { label: None, layout: Some(&layout),
            vertex: wgpu::VertexState { module: &smod, entry_point: Some(vs), compilation_options: Default::default(), buffers: &bufs.iter().cloned().map(Some).collect::<Vec<_>>() },
            primitive: Default::default(), depth_stencil: None, multisample: Default::default(),
            fragment: Some(wgpu::FragmentState { module: &smod, entry_point: Some(fs), compilation_options: Default::default(),
                targets: &[Some(wgpu::ColorTargetState { format: wgpu::TextureFormat::Rgba8Unorm, blend: Some(blend), write_mask: wgpu::ColorWrites::ALL })] }),
            multiview_mask: None, cache: None })
    };
    let space_pipe = spipe("vs_space", "fs_space", &[], wgpu::BlendState::REPLACE);
    let planet_pipe = spipe("vs_body", "fs_planet", &vl, premul);
    let star_pipe = spipe("vs_body", "fs_star", &vl, premul);
    // 3D mode (mode 4): mesh.wgsl, a shadow map and the mesh pipelines
    let mmod = device.create_shader_module(wgpu::ShaderModuleDescriptor { label: Some("mesh"), source: wgpu::ShaderSource::Wgsl(include_str!("mesh.wgsl").into()) });
    let usize3 = U3 * 4;
    let ubuf = device.create_buffer(&wgpu::BufferDescriptor { label: Some("m3u"), size: usize3 as u64, usage: wgpu::BufferUsages::UNIFORM | wgpu::BufferUsages::COPY_DST, mapped_at_creation: false });
    let bgl0 = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor { label: None, entries: &[
        wgpu::BindGroupLayoutEntry { binding: 0, visibility: vis, count: None, ty: wgpu::BindingType::Buffer { ty: wgpu::BufferBindingType::Uniform, has_dynamic_offset: false, min_binding_size: None } }] });
    let bgl1 = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor { label: None, entries: &[
        wgpu::BindGroupLayoutEntry { binding: 0, visibility: wgpu::ShaderStages::FRAGMENT, count: None, ty: wgpu::BindingType::Texture { sample_type: wgpu::TextureSampleType::Depth, view_dimension: wgpu::TextureViewDimension::D2, multisampled: false } },
        wgpu::BindGroupLayoutEntry { binding: 1, visibility: wgpu::ShaderStages::FRAGMENT, count: None, ty: wgpu::BindingType::Sampler(wgpu::SamplerBindingType::Comparison) }] });
    let stex = device.create_texture(&wgpu::TextureDescriptor { label: Some("shadow"), size: wgpu::Extent3d { width: SHADOW, height: SHADOW, depth_or_array_layers: 1 },
        mip_level_count: 1, sample_count: 1, dimension: wgpu::TextureDimension::D2, format: wgpu::TextureFormat::Depth32Float,
        usage: wgpu::TextureUsages::RENDER_ATTACHMENT | wgpu::TextureUsages::TEXTURE_BINDING, view_formats: &[], texture_binding_view_dimension: None });
    let sview = stex.create_view(&Default::default());
    let ssamp = device.create_sampler(&wgpu::SamplerDescriptor { mag_filter: wgpu::FilterMode::Linear, min_filter: wgpu::FilterMode::Linear,
        compare: Some(wgpu::CompareFunction::LessEqual), ..Default::default() });
    let bg0 = device.create_bind_group(&wgpu::BindGroupDescriptor { label: None, layout: &bgl0, entries: &[wgpu::BindGroupEntry { binding: 0, resource: ubuf.as_entire_binding() }] });
    let bg1 = device.create_bind_group(&wgpu::BindGroupDescriptor { label: None, layout: &bgl1, entries: &[
        wgpu::BindGroupEntry { binding: 0, resource: wgpu::BindingResource::TextureView(&sview) }, wgpu::BindGroupEntry { binding: 1, resource: wgpu::BindingResource::Sampler(&ssamp) }] });
    let mlay = device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor { label: None, bind_group_layouts: &[Some(&bgl0), Some(&bgl1)], immediate_size: 0 });
    let slay = device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor { label: None, bind_group_layouts: &[Some(&bgl0)], immediate_size: 0 });
    let mv = wgpu::vertex_attr_array![0 => Float32x3, 1 => Snorm8x4, 2 => Unorm8x4, 3 => Unorm8x4];
    let mi = wgpu::vertex_attr_array![4 => Float32x4, 5 => Float32x4, 6 => Float32x4, 7 => Float32x4, 8 => Float32x4, 9 => Float32x3];
    let mi = [mi[0], mi[1], mi[2], mi[3], mi[4], mi[5]].map(|mut a| { a.offset += 4; a });
    let mbufs = [Some(wgpu::VertexBufferLayout { array_stride: 24, step_mode: wgpu::VertexStepMode::Vertex, attributes: &mv }),
        Some(wgpu::VertexBufferLayout { array_stride: (INST * 4) as u64, step_mode: wgpu::VertexStepMode::Instance, attributes: &mi })];
    let depth = |fmt: wgpu::TextureFormat, bias: wgpu::DepthBiasState| Some(wgpu::DepthStencilState { format: fmt, depth_write_enabled: Some(true), depth_compare: Some(wgpu::CompareFunction::Less), stencil: Default::default(), bias });
    let m_pipe = device.create_render_pipeline(&wgpu::RenderPipelineDescriptor { label: Some("mesh"), layout: Some(&mlay),
        vertex: wgpu::VertexState { module: &mmod, entry_point: Some("vs_mesh"), compilation_options: Default::default(), buffers: &mbufs },
        primitive: wgpu::PrimitiveState { cull_mode: None, ..Default::default() }, depth_stencil: depth(wgpu::TextureFormat::Depth24Plus, Default::default()),
        multisample: wgpu::MultisampleState { count: 4, ..Default::default() },
        fragment: Some(wgpu::FragmentState { module: &mmod, entry_point: Some("fs_mesh"), compilation_options: Default::default(),
            targets: &[Some(wgpu::ColorTargetState { format: wgpu::TextureFormat::Rgba8Unorm, blend: None, write_mask: wgpu::ColorWrites::ALL }),
                Some(wgpu::ColorTargetState { format: wgpu::TextureFormat::Rgba8Unorm, blend: None, write_mask: wgpu::ColorWrites::ALL })] }),
        multiview_mask: None, cache: None });
    // see-through meshes of light: the same pass, after the solid ones; added onto the colour and the glow, depth tested, never written
    let addb = Some(wgpu::BlendState { color: wgpu::BlendComponent { src_factor: wgpu::BlendFactor::One, dst_factor: wgpu::BlendFactor::One, operation: wgpu::BlendOperation::Add },
        alpha: wgpu::BlendComponent { src_factor: wgpu::BlendFactor::Zero, dst_factor: wgpu::BlendFactor::One, operation: wgpu::BlendOperation::Add } });
    let fx_pipe = device.create_render_pipeline(&wgpu::RenderPipelineDescriptor { label: Some("fx"), layout: Some(&mlay),
        vertex: wgpu::VertexState { module: &mmod, entry_point: Some("vs_mesh"), compilation_options: Default::default(), buffers: &mbufs },
        primitive: wgpu::PrimitiveState { cull_mode: None, ..Default::default() },
        depth_stencil: Some(wgpu::DepthStencilState { format: wgpu::TextureFormat::Depth24Plus, depth_write_enabled: Some(false), depth_compare: Some(wgpu::CompareFunction::Less), stencil: Default::default(), bias: Default::default() }),
        multisample: wgpu::MultisampleState { count: 4, ..Default::default() },
        fragment: Some(wgpu::FragmentState { module: &mmod, entry_point: Some("fs_fx"), compilation_options: Default::default(),
            targets: &[Some(wgpu::ColorTargetState { format: wgpu::TextureFormat::Rgba8Unorm, blend: addb, write_mask: wgpu::ColorWrites::ALL }),
                Some(wgpu::ColorTargetState { format: wgpu::TextureFormat::Rgba8Unorm, blend: addb, write_mask: wgpu::ColorWrites::ALL })] }),
        multiview_mask: None, cache: None });
    let s_pipe = device.create_render_pipeline(&wgpu::RenderPipelineDescriptor { label: Some("shadow"), layout: Some(&slay),
        vertex: wgpu::VertexState { module: &mmod, entry_point: Some("vs_shadow"), compilation_options: Default::default(), buffers: &mbufs },
        primitive: wgpu::PrimitiveState { cull_mode: None, ..Default::default() },
        depth_stencil: depth(wgpu::TextureFormat::Depth32Float, wgpu::DepthBiasState { constant: 2, slope_scale: 2.0, clamp: 0.0 }),
        multisample: Default::default(), fragment: Some(wgpu::FragmentState { module: &mmod, entry_point: Some("fs_shadow"), compilation_options: Default::default(), targets: &[] }),
        multiview_mask: None, cache: None });
    let ibuf3 = device.create_buffer(&wgpu::BufferDescriptor { label: Some("m3inst"), size: (256 * INST * 4) as u64, usage: wgpu::BufferUsages::VERTEX | wgpu::BufferUsages::COPY_DST, mapped_at_creation: false });
    let m3 = Mode3 { meshes: vec![], inst: vec![], cam: vec![], pipe: m_pipe, spipe: s_pipe, fxpipe: fx_pipe, fx: vec![], ubuf, bg0, bg1, sview, ibuf: ibuf3, icap: 256, msaa: None, shadow_dirty: true };
    let vbuf = device.create_buffer(&wgpu::BufferDescriptor { label: None, size: (MAXV * std::mem::size_of::<Vtx>()) as u64,
        usage: wgpu::BufferUsages::VERTEX | wgpu::BufferUsages::COPY_DST, mapped_at_creation: false });
    let ibuf = device.create_buffer(&wgpu::BufferDescriptor { label: None, size: (MAXV * 3 * 4) as u64,
        usage: wgpu::BufferUsages::INDEX | wgpu::BufferUsages::COPY_DST, mapped_at_creation: false });

    let freeze = param("freeze").and_then(|s| s.parse().ok()).unwrap_or(-1.0);
    let mode = 2;
    let backend = match info.backend { wgpu::Backend::BrowserWebGpu => "WebGPU", wgpu::Backend::Gl => "WebGL2", _ => "?" }.to_string();
    Ok(Engine { device, queue, surface, config, alpha_pipe, add_pipe, post_pipe, space_pipe, planet_pipe, star_pipe, space: vec![], bodies: vec![], bgl, sampler, globals, texs: vec![], owned: HashMap::new(), post_bg: None, scene_tex: None,
        vbuf, ibuf, backend, mode, t: 0.0, last: 0.0, freeze,
        post_bgl, glow_view: None, tex_names: HashMap::new(), scene: vec![], m3 })
}
