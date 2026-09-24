"use client";

import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useRef } from "react";
import * as THREE from "three";
import { EffectComposer } from "three/examples/jsm/postprocessing/EffectComposer.js";
import { OutputPass } from "three/examples/jsm/postprocessing/OutputPass.js";
import { ShaderPass } from "three/examples/jsm/postprocessing/ShaderPass.js";
import { TexturePass } from "three/examples/jsm/postprocessing/TexturePass.js";

export type PixelLookSettings = {
  /** 每个像素块的边长（CSS 像素）。场景实际按 CSS尺寸/pixelSize 的分辨率渲染。 */
  pixelSize: number;
  /** 色阶量化级数（配合 Bayer 抖动模拟有限色板）。 */
  posterizeLevels: number;
  /** 色阶量化混合比例（0-1）。 */
  posterizeMix: number;
  /** 饱和度倍率。 */
  saturation: number;
  /** 暗角强度（0-1）。 */
  vignette: number;
};

export const DEFAULT_PIXEL_LOOK_SETTINGS: PixelLookSettings = {
  pixelSize: 2.0,
  posterizeLevels: 9,
  posterizeMix: 0.8,
  saturation: 1.08,
  vignette: 0.2,
};

/**
 * 风格化调色：Bayer 有序抖动的色阶量化（模拟有限色板的水彩颗粒）、
 * 饱和度微增、边缘暗角。位于 OutputPass 之后，在 sRGB 显示空间执行，
 * 抖动图案与像素块对齐而不是与设备像素对齐。
 */
const GradeShader = {
  uniforms: {
    tDiffuse: { value: null as THREE.Texture | null },
    blockSize: { value: 2.0 },
    posterizeLevels: { value: DEFAULT_PIXEL_LOOK_SETTINGS.posterizeLevels },
    posterizeMix: { value: DEFAULT_PIXEL_LOOK_SETTINGS.posterizeMix },
    saturation: { value: DEFAULT_PIXEL_LOOK_SETTINGS.saturation },
    vignette: { value: DEFAULT_PIXEL_LOOK_SETTINGS.vignette },
  },
  vertexShader: /* glsl */ `
    varying vec2 vUv;
    void main() {
      vUv = uv;
      gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
    }
  `,
  fragmentShader: /* glsl */ `
    uniform sampler2D tDiffuse;
    uniform float blockSize;
    uniform float posterizeLevels;
    uniform float posterizeMix;
    uniform float saturation;
    uniform float vignette;
    varying vec2 vUv;

    float bayer2(vec2 a) {
      a = floor(a);
      return fract(dot(a, vec2(0.5, a.y * 0.75)));
    }

    float bayer4(vec2 a) {
      return bayer2(0.5 * a) * 0.25 + bayer2(a);
    }

    void main() {
      vec4 color = texture2D(tDiffuse, vUv);
      float dither = bayer4(gl_FragCoord.xy / blockSize);
      vec3 quantized = floor(color.rgb * posterizeLevels + dither) / posterizeLevels;
      color.rgb = mix(color.rgb, quantized, posterizeMix);
      float luma = dot(color.rgb, vec3(0.2126, 0.7152, 0.0722));
      color.rgb = mix(vec3(luma), color.rgb, saturation);
      float radial = length(vUv - 0.5) * 1.25;
      color.rgb *= 1.0 - vignette * smoothstep(0.42, 0.85, radial);
      gl_FragColor = color;
    }
  `,
};

/**
 * 舞台像素风格：把整个场景渲染到低分辨率 RenderTexture（最近邻放大），
 * 让光照和几何锯齿天然咬合在像素网格上，再叠加 Bayer 抖动色阶量化与暗角。
 * 参考 A Short Hike 的实现思路。挂载后接管 R3F 渲染（priority > 0），卸载恢复。
 */
export function PixelLookEffects({
  settings,
}: {
  settings?: Partial<PixelLookSettings>;
}) {
  const gl = useThree((state) => state.gl);
  const scene = useThree((state) => state.scene);
  const camera = useThree((state) => state.camera);
  const size = useThree((state) => state.size);
  const dpr = useThree((state) => state.viewport.dpr);
  const invalidate = useThree((state) => state.invalidate);

  const pipelineRef = useRef<{
    composer: EffectComposer;
    gradePass: ShaderPass;
    lowResTarget: THREE.WebGLRenderTarget;
  } | null>(null);

  useEffect(() => {
    const resolved = { ...DEFAULT_PIXEL_LOOK_SETTINGS, ...settings };
    const lowResTarget = new THREE.WebGLRenderTarget(1, 1, {
      minFilter: THREE.NearestFilter,
      magFilter: THREE.NearestFilter,
      type: THREE.HalfFloatType,
      depthBuffer: true,
    });
    const composer = new EffectComposer(gl);
    const texturePass = new TexturePass(lowResTarget.texture);
    composer.addPass(texturePass);
    composer.addPass(new OutputPass());
    const gradePass = new ShaderPass(GradeShader);
    gradePass.uniforms.posterizeLevels.value = resolved.posterizeLevels;
    gradePass.uniforms.posterizeMix.value = resolved.posterizeMix;
    gradePass.uniforms.saturation.value = resolved.saturation;
    gradePass.uniforms.vignette.value = resolved.vignette;
    composer.addPass(gradePass);
    const pipeline = { composer, gradePass, lowResTarget };
    pipelineRef.current = pipeline;
    invalidate();
    return () => {
      pipelineRef.current = null;
      composer.dispose();
      lowResTarget.dispose();
    };
  }, [camera, gl, invalidate, scene, settings]);

  useEffect(() => {
    const pipeline = pipelineRef.current;
    if (!pipeline) return;
    const resolved = { ...DEFAULT_PIXEL_LOOK_SETTINGS, ...settings };
    const pixelSize = Math.max(1, resolved.pixelSize);
    // 低分辨率渲染目标的尺寸以像素块为粒度，dpr 在这里恰好约掉
    const targetWidth = Math.max(1, Math.round(size.width / pixelSize));
    const targetHeight = Math.max(1, Math.round(size.height / pixelSize));
    pipeline.lowResTarget.setSize(targetWidth, targetHeight);
    pipeline.composer.setPixelRatio(dpr);
    pipeline.composer.setSize(size.width, size.height);
    pipeline.gradePass.uniforms.blockSize.value = pixelSize * dpr;
    invalidate();
  }, [dpr, invalidate, settings, size.height, size.width]);

  useFrame(() => {
    const pipeline = pipelineRef.current;
    if (!pipeline) return;
    gl.setRenderTarget(pipeline.lowResTarget);
    gl.render(scene, camera);
    gl.setRenderTarget(null);
    pipeline.composer.render();
  }, 1);

  return null;
}
