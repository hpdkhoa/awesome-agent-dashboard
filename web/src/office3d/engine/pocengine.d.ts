/* tslint:disable */
/* eslint-disable */

export class Engine {
    private constructor();
    free(): void;
    [Symbol.dispose](): void;
    /**
     * 3D mode: add a mesh (vertices 24 bytes each: pos f32 x3, normal snorm8 x4, colour unorm8 x4, params unorm8 x4;
     * indices u32); returns its id
     */
    add_mesh(verts: Uint8Array | number[], idx: Uint32Array | number[]): number;
    /**
     * 3D mode: a see-through mesh of light (a shield, a beam): the same vertex layout, drawn after the solid meshes and
     * added onto them (no depth write, no shadow); mesh.wgsl fs_fx. The owner, 2026-12-24: "I want a void shield"
     */
    add_mesh_fx(verts: Uint8Array | number[], idx: Uint32Array | number[]): number;
    /**
     * add an RGBA texture (straight alpha); premultiplied and mip-mapped here
     */
    add_texture(w: number, h: number, data: Uint8Array | number[]): number;
    /**
     * asset loader: a texture with a name (the file name); returns its index
     */
    add_texture_named(name: string, w: number, h: number, data: Uint8Array | number[]): number;
    backend(): string;
    frame(now_ms: number, w: number, h: number): void;
    /**
     * free a texture's GPU memory; its index stays and draws nothing (a 1 x 1 clear texel)
     */
    free_texture(id: number): void;
    /**
     * space mode bodies, 16 floats each, drawn in the order given (far first), in canvas pixels: type (0 planet, 1 star),
     * kind (planet 0..10, star 0 white, 1 pulsar, 2 nursery, 3 remnant, 4 binary, 5 white dwarf, 6 yellow), centre x, y,
     * half size, Q (half size / radius, planets), light xyz (view space), glow, fade, seed, beam axis xyz (pulsar), -
     */
    set_bodies(data: Float32Array | number[]): void;
    /**
     * 3D mode camera and light (mesh.wgsl struct U): view-projection 16, sun view-projection 16, eye xyz + time,
     * sun direction + night, sun colour + shadow strength, sky ambient + exposure, ground ambient + fog density,
     * fog colour + light count, then 64 lights (position + radius, colour + intensity; pad to 512 floats), then the lamp
     * grid: x0, y0, cell size, cells per side, and 32 x 32 cells of 8 lamp indices as bytes (2 u32 each, sent as f32 bits)
     */
    set_cam3(data: Float32Array | number[]): void;
    /**
     * 3D mode instances, 24 floats each, grouped by mesh: mesh id, model matrix 16 (column major), tint rgb + low cut (tint.a), glow, phase, cut height (0 = none)
     */
    set_inst3(data: Float32Array | number[]): void;
    set_mode(m: number): void;
    /**
     * space mode (mode 3, the Office galaxy feeling, the owner 2026-12-17: "upgrade our engine to have the same effect and
     * feature to support at least this galaxy feeling"): the camera for the space pass, 16 floats: centre xyz, forward xyz,
     * right xyz, up xyz, fov (tan of half the height), black hole scale, galaxy turn (rad), on (0 or 1)
     */
    set_space(data: Float32Array | number[]): void;
    /**
     * office scene: flat sprite list, 11 floats each: tex, cx, cy, half w, half h, rot, r, g, b, a, add (0/1); logical 1280 x 720
     */
    set_sprites(data: Float32Array | number[]): void;
    tex_id(name: string): number;
    time(): number;
    /**
     * change a texture in place (the town ground, redrawn on each turn, drag or zoom): the old one is dropped, the index
     * stays; one mip level, so a frequent upload costs only the copy (the owner, 2026-12-16: "B. Our engine, add texture
     * update to it")
     */
    update_texture(id: number, w: number, h: number, data: Uint8Array | number[]): void;
}

export function start(canvas: HTMLCanvasElement): Promise<Engine>;

export type InitInput = RequestInfo | URL | Response | BufferSource | WebAssembly.Module;

export interface InitOutput {
    readonly memory: WebAssembly.Memory;
    readonly __wbg_engine_free: (a: number, b: number) => void;
    readonly engine_add_mesh: (a: number, b: number, c: number, d: number, e: number) => number;
    readonly engine_add_mesh_fx: (a: number, b: number, c: number, d: number, e: number) => number;
    readonly engine_add_texture: (a: number, b: number, c: number, d: number, e: number) => number;
    readonly engine_add_texture_named: (a: number, b: number, c: number, d: number, e: number, f: number, g: number) => number;
    readonly engine_backend: (a: number) => [number, number];
    readonly engine_frame: (a: number, b: number, c: number, d: number) => void;
    readonly engine_free_texture: (a: number, b: number) => void;
    readonly engine_set_bodies: (a: number, b: number, c: number) => void;
    readonly engine_set_cam3: (a: number, b: number, c: number) => void;
    readonly engine_set_inst3: (a: number, b: number, c: number) => void;
    readonly engine_set_mode: (a: number, b: number) => void;
    readonly engine_set_space: (a: number, b: number, c: number) => void;
    readonly engine_set_sprites: (a: number, b: number, c: number) => void;
    readonly engine_tex_id: (a: number, b: number, c: number) => number;
    readonly engine_time: (a: number) => number;
    readonly engine_update_texture: (a: number, b: number, c: number, d: number, e: number, f: number) => void;
    readonly start: (a: any) => any;
    readonly wasm_bindgen_4824cd55fa362f71___convert__closures_____invoke___js_sys_87abd1461b461a4f___Function_fn_wasm_bindgen_4824cd55fa362f71___JsValue_____wasm_bindgen_4824cd55fa362f71___sys__Undefined___js_sys_87abd1461b461a4f___Function_fn_wasm_bindgen_4824cd55fa362f71___JsValue_____wasm_bindgen_4824cd55fa362f71___sys__Undefined_______true_: (a: number, b: number, c: any, d: any) => void;
    readonly wasm_bindgen_4824cd55fa362f71___convert__closures_____invoke___wasm_bindgen_4824cd55fa362f71___JsValue__core_608f92abc48d28da___result__Result_____wasm_bindgen_4824cd55fa362f71___JsError___true_: (a: number, b: number, c: any) => [number, number];
    readonly wasm_bindgen_4824cd55fa362f71___convert__closures_____invoke___wasm_bindgen_4824cd55fa362f71___sys__JsNullable_wgpu_ff335b03108287a3___backend__webgpu__webgpu_sys__gen_GpuAdapter__GpuAdapter___core_608f92abc48d28da___result__Result_____wasm_bindgen_4824cd55fa362f71___JsError___true_: (a: number, b: number, c: any) => [number, number];
    readonly wasm_bindgen_4824cd55fa362f71___convert__closures_____invoke___wasm_bindgen_4824cd55fa362f71___sys__JsNullable_wgpu_ff335b03108287a3___backend__webgpu__webgpu_sys__gen_GpuAdapter__GpuAdapter___core_608f92abc48d28da___result__Result_____wasm_bindgen_4824cd55fa362f71___JsError___true__21: (a: number, b: number, c: any) => [number, number];
    readonly wasm_bindgen_4824cd55fa362f71___convert__closures_____invoke___wasm_bindgen_4824cd55fa362f71___sys__JsNullable_wgpu_ff335b03108287a3___backend__webgpu__webgpu_sys__gen_GpuAdapter__GpuAdapter___core_608f92abc48d28da___result__Result_____wasm_bindgen_4824cd55fa362f71___JsError___true__22: (a: number, b: number, c: any) => [number, number];
    readonly wasm_bindgen_4824cd55fa362f71___convert__closures_____invoke___wgpu_ff335b03108287a3___backend__webgpu__webgpu_sys__gen_GpuUncapturedErrorEvent__GpuUncapturedErrorEvent______true_: (a: number, b: number, c: any) => void;
    readonly __wbindgen_malloc: (a: number, b: number) => number;
    readonly __wbindgen_realloc: (a: number, b: number, c: number, d: number) => number;
    readonly __wbindgen_free: (a: number, b: number, c: number) => void;
    readonly __wbindgen_exn_store: (a: number) => void;
    readonly __externref_table_alloc: () => number;
    readonly __wbindgen_externrefs: WebAssembly.Table;
    readonly __wbindgen_destroy_closure: (a: number, b: number) => void;
    readonly __externref_table_dealloc: (a: number) => void;
    readonly __wbindgen_start: () => void;
}

export type SyncInitInput = BufferSource | WebAssembly.Module;

/**
 * Instantiates the given `module`, which can either be bytes or
 * a precompiled `WebAssembly.Module`.
 *
 * @param {{ module: SyncInitInput }} module - Passing `SyncInitInput` directly is deprecated.
 *
 * @returns {InitOutput}
 */
export function initSync(module: { module: SyncInitInput } | SyncInitInput): InitOutput;

/**
 * If `module_or_path` is {RequestInfo} or {URL}, makes a request and
 * for everything else, calls `WebAssembly.instantiate` directly.
 *
 * @param {{ module_or_path: InitInput | Promise<InitInput> }} module_or_path - Passing `InitInput` directly is deprecated.
 *
 * @returns {Promise<InitOutput>}
 */
export default function __wbg_init (module_or_path?: { module_or_path: InitInput | Promise<InitInput> } | InitInput | Promise<InitInput>): Promise<InitOutput>;
