import { Component, Suspense, useRef, type ReactNode } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import { ContactShadows, Environment, Float, Lightformer, PresentationControls } from "@react-three/drei";
import { Bloom, EffectComposer, Vignette } from "@react-three/postprocessing";
import * as THREE from "three";
import { hasModel, ItemShard, MODELS, RIM } from "./models";

// Also honours ?still in the URL (handy for screenshots and reviewing the models).
const reduceMotion = () =>
  typeof window !== "undefined" &&
  (window.matchMedia("(prefers-reduced-motion: reduce)").matches || new URLSearchParams(window.location.search).has("still"));

/** Slow turntable spin; the item settles back when the visitor lets go of it. */
function Turntable({ children, speed }: { children: ReactNode; speed: number }) {
  const ref = useRef<THREE.Group>(null);
  useFrame((_, dt) => {
    if (ref.current) ref.current.rotation.y += dt * speed;
  });
  return <group ref={ref}>{children}</group>;
}

/** The glowing display ring the item hovers over. */
function Plinth({ color }: { color: string }) {
  return (
    <group position={[0, -1.75, 0]} rotation={[-Math.PI / 2, 0, 0]}>
      <mesh>
        <torusGeometry args={[1.15, 0.012, 8, 128]} />
        <meshBasicMaterial color={color} toneMapped={false} />
      </mesh>
      <mesh>
        <torusGeometry args={[1.4, 0.006, 8, 128]} />
        <meshBasicMaterial color={color} toneMapped={false} transparent opacity={0.35} />
      </mesh>
      <mesh position={[0, 0, -0.01]}>
        <circleGeometry args={[1.15, 64]} />
        <meshBasicMaterial color={color} transparent opacity={0.03} />
      </mesh>
    </group>
  );
}

class StageBoundary extends Component<{ fallback: ReactNode; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}

type Props = {
  itemKey: string;
  /** Used when the item has no hand-built model: tints the shard. */
  tint?: string;
  /** Shown if WebGL isn't available. */
  fallback: ReactNode;
  /** Item icon floated over the shard, for items without a hand-built model. */
  icon?: string;
  label: string;
};

export function ItemStage({ itemKey, tint = "#E3B54A", fallback, label, icon }: Props) {
  const still = reduceMotion();
  const Model = hasModel(itemKey) ? MODELS[itemKey] : null;
  const rim = hasModel(itemKey) ? RIM[itemKey] : tint;
  return (
    <StageBoundary fallback={fallback}>
      <div className="stage" role="img" aria-label={label}>
        <Canvas
          dpr={[1, 2]}
          camera={{ position: [0, 0.1, 7.4], fov: 34 }}
          gl={{ antialias: true, toneMapping: THREE.ACESFilmicToneMapping, alpha: true }}
          frameloop={still ? "demand" : "always"}
          onCreated={({ scene }) => { scene.background = new THREE.Color("#0C1024"); }}
        >
          <ambientLight intensity={0.25} />
          <spotLight position={[2.5, 6, 4]} angle={0.4} penumbra={0.8} intensity={38} color="#FFF4DD" />
          <pointLight position={[-3, -0.5, -2.5]} intensity={18} color={rim} />
          <pointLight position={[3, 1, -3]} intensity={12} color="#7A6CFF" />
          <Environment resolution={256}>
            <Lightformer form="rect" intensity={3} position={[0, 4, 2]} scale={[6, 1.5, 1]} />
            <Lightformer form="rect" intensity={0.55} position={[0, 0.5, 7]} scale={[10, 6, 1]} />
            <Lightformer form="rect" intensity={1.6} color="#D6DCF5" position={[-4, 0, 0]} rotation-y={Math.PI / 2} scale={[4, 2, 1]} />
            <Lightformer form="ring" intensity={1.2} color="#9C8CFF" position={[3, 1, -3]} scale={2} />
          </Environment>
          <Suspense fallback={null}>
            <PresentationControls global={false} cursor snap polar={[-0.3, 0.3]} azimuth={[-0.8, 0.8]}>
              <Float speed={still ? 0 : 1.6} rotationIntensity={still ? 0 : 0.25} floatIntensity={still ? 0 : 0.6}>
                <Turntable speed={still ? 0 : 0.35}>
                  {Model ? <Model /> : <ItemShard color={tint} />}
                </Turntable>
              </Float>
            </PresentationControls>
          </Suspense>
          <Plinth color={rim} />
          <ContactShadows position={[0, -1.76, 0]} opacity={0.55} blur={2.6} scale={6} far={3} color="#000000" />
          <EffectComposer multisampling={4}>
            <Bloom mipmapBlur luminanceThreshold={0.9} intensity={1.0} radius={0.7} />
            <Vignette eskil={false} offset={0.25} darkness={0.55} />
          </EffectComposer>
        </Canvas>
        {!Model && icon && <img className="stage-icon" src={icon} alt="" style={{ boxShadow: `0 0 0 1px ${tint}66, 0 0 60px ${tint}55` }} />}
      </div>
    </StageBoundary>
  );
}
