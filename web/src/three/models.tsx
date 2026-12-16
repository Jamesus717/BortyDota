// Stylised, hand-built 3D takes on three iconic Dota items. Built from primitives
// and extruded outlines (no game assets), tuned to read well under bloom.
import { useMemo } from "react";
import * as THREE from "three";

const GOLD = "#E3B54A";
const STEEL = "#DDE6EE";

/** Centre of a shape's outline, so the solid and its edge glow line up exactly. */
function shapeCentre(shape: THREE.Shape) {
  const box = new THREE.Box2().setFromPoints(shape.getPoints(64));
  return box.getCenter(new THREE.Vector2());
}

function useExtrude(shape: THREE.Shape, depth: number, bevel = 0.025) {
  return useMemo(() => {
    const g = new THREE.ExtrudeGeometry(shape, {
      depth, bevelEnabled: true, bevelThickness: bevel, bevelSize: bevel,
      bevelSegments: 3, curveSegments: 48,
    });
    const c = shapeCentre(shape);
    g.translate(-c.x, -c.y, -depth / 2);
    return g;
  }, [shape, depth, bevel]);
}

const gold = <meshStandardMaterial color={GOLD} metalness={1} roughness={0.28} />;

/** A thin glowing tube traced around a blade's outer edge. Reads from every angle. */
function EdgeGlow({ shape, color, radius = 0.02, offset = 0.035 }: { shape: THREE.Shape; color: string; radius?: number; offset?: number }) {
  const geo = useMemo(() => {
    const c = shapeCentre(shape);
    const raw = shape.getSpacedPoints(160);
    raw.pop(); // closed outline repeats its first point
    // Push each point outward along the edge normal, past the extrude bevel.
    const out = THREE.ShapeUtils.isClockWise(raw) ? -1 : 1;
    const pts = raw.map((p, i) => {
      const a = raw[(i - 1 + raw.length) % raw.length], b = raw[(i + 1) % raw.length];
      const n = new THREE.Vector2(b.y - a.y, -(b.x - a.x)).normalize().multiplyScalar(offset * out);
      return new THREE.Vector3(p.x + n.x - c.x, p.y + n.y - c.y, 0);
    });
    return new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts, true), 320, radius, 8, true);
  }, [shape, radius, offset]);
  return (
    <mesh geometry={geo}>
      <meshBasicMaterial color={color} toneMapped={false} />
    </mesh>
  );
}

// ---------------------------------------------------------------- Blink Dagger
export function BlinkDagger() {
  const blade = useMemo(() => {
    const s = new THREE.Shape();
    s.moveTo(-0.2, 0);
    s.bezierCurveTo(-0.55, 0.9, 0.05, 1.75, 0.8, 2.2);
    s.bezierCurveTo(0.3, 1.6, 0.05, 0.85, 0.2, 0);
    s.closePath();
    const hole = new THREE.Path();
    hole.absarc(-0.02, 0.42, 0.075, 0, Math.PI * 2, false);
    s.holes.push(hole);
    const notch = new THREE.Path();
    notch.absarc(0.0, 0.85, 0.05, 0, Math.PI * 2, false);
    s.holes.push(notch);
    return s;
  }, []);
  const bladeGeo = useExtrude(blade, 0.05);
  return (
    <group position={[0, 0.15, 0]} rotation={[0, 0, -0.35]}>
      <group position={[0, 1.15, 0]}>
        <mesh geometry={bladeGeo}>
          <meshPhysicalMaterial color={STEEL} metalness={0.9} roughness={0.24} clearcoat={1} clearcoatRoughness={0.1} />
        </mesh>
        <EdgeGlow shape={blade} color="#5BE6F2" />
      </group>
      {/* guard */}
      <mesh position={[0, 0.02, 0]}>
        <boxGeometry args={[0.55, 0.08, 0.17]} />
        <meshStandardMaterial color="#2C4FA8" metalness={0.8} roughness={0.3} />
      </mesh>
      {/* wrapped grip */}
      <mesh position={[0, -0.45, 0]}>
        <cylinderGeometry args={[0.095, 0.11, 0.9, 24]} />
        <meshStandardMaterial color="#1E3F96" metalness={0.25} roughness={0.55} />
      </mesh>
      {[-0.15, -0.38, -0.61, -0.84].map((y) => (
        <mesh key={y} position={[0, y, 0]} rotation={[Math.PI / 2, 0, 0]}>
          <torusGeometry args={[0.108, 0.018, 12, 32]} />
          {gold}
        </mesh>
      ))}
      {/* spiral pommel */}
      <mesh position={[0, -1.02, 0]}>
        <torusGeometry args={[0.13, 0.04, 16, 48, Math.PI * 1.6]} />
        {gold}
      </mesh>
      <mesh position={[0, -1.02, 0]}>
        <sphereGeometry args={[0.05, 16, 16]} />
        <meshBasicMaterial color="#5BE6F2" toneMapped={false} />
      </mesh>
    </group>
  );
}

// ---------------------------------------------------------------- Battle Fury
export function BattleFury() {
  const head = useMemo(() => {
    const s = new THREE.Shape();
    s.moveTo(0, 0.22);
    s.quadraticCurveTo(0.45, 0.32, 0.95, 0.8);
    s.quadraticCurveTo(1.3, 0, 0.95, -0.8);
    s.quadraticCurveTo(0.45, -0.32, 0, -0.22);
    s.closePath();
    const cut = new THREE.Path();
    cut.absarc(0.55, 0, 0.12, 0, Math.PI * 2, false);
    s.holes.push(cut);
    return s;
  }, []);
  const headGeo = useExtrude(head, 0.05);
  const c = useMemo(() => shapeCentre(head), [head]);
  const steel = <meshPhysicalMaterial color="#E8E1D8" metalness={1} roughness={0.22} clearcoat={1} />;
  return (
    <group rotation={[0, 0, 0.25]} position={[0, -0.1, 0]}>
      {/* haft */}
      <mesh>
        <cylinderGeometry args={[0.065, 0.075, 3.1, 20]} />
        <meshStandardMaterial color="#6A4220" metalness={0.15} roughness={0.6} />
      </mesh>
      {[-1.1, -0.5, 0.1, 0.65].map((y) => (
        <mesh key={y} position={[0, y, 0]} rotation={[Math.PI / 2, 0, 0]}>
          <torusGeometry args={[0.078, 0.022, 12, 32]} />
          {gold}
        </mesh>
      ))}
      {/* double head */}
      <group position={[0, 1.05, 0]}>
        {[1, -1].map((side) => (
          <group key={side} scale={[side, 1, 1]} position={[side * (0.06 + c.x), c.y, 0]}>
            <mesh geometry={headGeo}>{steel}</mesh>
            <EdgeGlow shape={head} color="#FF7A2E" radius={0.026} />
          </group>
        ))}
        <mesh position={[0, 0, 0]}>
          <cylinderGeometry args={[0.14, 0.14, 0.5, 6]} />
          {gold}
        </mesh>
        <mesh position={[0, 0.48, 0]}>
          <coneGeometry args={[0.09, 0.45, 6]} />
          {steel}
        </mesh>
      </group>
      <mesh position={[0, -1.62, 0]}>
        <sphereGeometry args={[0.11, 20, 20]} />
        {gold}
      </mesh>
    </group>
  );
}

// ---------------------------------------------------------------- Black King Bar
export function BlackKingBar() {
  const curve = useMemo(
    () => new THREE.CatmullRomCurve3([
      new THREE.Vector3(-1.45, -0.25, 0), new THREE.Vector3(-0.6, 0.16, 0.05),
      new THREE.Vector3(0.45, 0.18, -0.05), new THREE.Vector3(1.25, -0.18, 0),
    ]),
    [],
  );
  const body = useMemo(() => new THREE.TubeGeometry(curve, 160, 0.2, 32, false), [curve]);

  // Gold filigree: strands spiralling both ways, so they cross into a diamond lattice.
  const strands = useMemo(() => {
    const frames = curve.computeFrenetFrames(240, false);
    return [[0, 1], [Math.PI, 1], [0, -1], [Math.PI, -1]].map(([phase, dir]) => {
      const pts: THREE.Vector3[] = [];
      for (let i = 0; i <= 240; i++) {
        const t = 0.06 + (i / 240) * 0.88;
        const a = dir * t * Math.PI * 5 + phase;
        const p = curve.getPointAt(t);
        const f = Math.round(t * 240);
        const off = frames.normals[f].clone().multiplyScalar(Math.cos(a) * 0.212)
          .add(frames.binormals[f].clone().multiplyScalar(Math.sin(a) * 0.212));
        pts.push(p.add(off));
      }
      return new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 480, 0.022, 8, false);
    });
  }, [curve]);

  const rings = useMemo(() => [0.08, 0.5, 0.86].map((t) => {
    const p = curve.getPointAt(t);
    const tan = curve.getTangentAt(t);
    const q = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 0, 1), tan);
    return { p, q };
  }), [curve]);

  const end = curve.getPointAt(1);
  const start = curve.getPointAt(0);
  const endTan = curve.getTangentAt(1);
  return (
    <group rotation={[0.15, 0.2, 0.35]}>
      <mesh geometry={body}>
        <meshPhysicalMaterial color="#141826" metalness={0.75} roughness={0.22} clearcoat={1} clearcoatRoughness={0.08} />
      </mesh>
      {strands.map((g, i) => (
        <mesh key={i} geometry={g}>
          <meshStandardMaterial color={GOLD} metalness={1} roughness={0.3} emissive="#6B4A10" emissiveIntensity={0.4} />
        </mesh>
      ))}
      {rings.map(({ p, q }, i) => (
        <mesh key={i} position={p} quaternion={q}>
          <torusGeometry args={[0.215, 0.045, 16, 48]} />
          {gold}
        </mesh>
      ))}
      {/* the head: gold skull with a glowing red eye and curled horns */}
      <group position={end} rotation={[0, 0, Math.atan2(endTan.y, endTan.x)]}>
        <mesh position={[0.18, 0, 0]} scale={[1.35, 1, 0.95]}>
          <sphereGeometry args={[0.32, 40, 40]} />
          {gold}
        </mesh>
        {/* the eye: a dark socket with a glowing red core, on both faces */}
        {[1, -1].map((z) => (
          <group key={z} position={[0.3, 0.05, 0.25 * z]}>
            <mesh scale={[1.3, 1, 0.5]}>
              <sphereGeometry args={[0.13, 24, 24]} />
              <meshStandardMaterial color="#2A0606" metalness={0.4} roughness={0.3} />
            </mesh>
            <mesh position={[0, 0, 0.03 * z]}>
              <sphereGeometry args={[0.075, 24, 24]} />
              <meshBasicMaterial color="#FF2A2A" toneMapped={false} />
            </mesh>
          </group>
        ))}
        {[1, -1].map((s) => (
          <mesh key={s} position={[-0.05, 0.2 * s, 0]} rotation={[0, 0, s * 0.9]}>
            <torusGeometry args={[0.24, 0.06, 14, 40, Math.PI * 1.25]} />
            {gold}
          </mesh>
        ))}
      </group>
      <mesh position={start}>
        <sphereGeometry args={[0.25, 24, 24]} />
        {gold}
      </mesh>
      <mesh position={start} quaternion={new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), curve.getTangentAt(0).negate())}>
        <coneGeometry args={[0.16, 0.5, 6]} />
        {gold}
      </mesh>
    </group>
  );
}

// ---------------------------------------------------------------- everything else
/** A faceted shard tinted by the item's verdict, for items without a hand-built model. */
export function ItemShard({ color }: { color: string }) {
  return (
    <group>
      <mesh scale={[0.8, 1.3, 0.8]}>
        <octahedronGeometry args={[1, 0]} />
        <meshPhysicalMaterial color={color} metalness={0.3} roughness={0.15} clearcoat={1} flatShading
          emissive={color} emissiveIntensity={0.35} transparent opacity={0.92} />
      </mesh>
      <mesh scale={[0.84, 1.36, 0.84]}>
        <octahedronGeometry args={[1, 0]} />
        <meshBasicMaterial color={color} wireframe toneMapped={false} />
      </mesh>
    </group>
  );
}

export const MODELS = { blink: BlinkDagger, bfury: BattleFury, black_king_bar: BlackKingBar } as const;
export type ModelKey = keyof typeof MODELS;
export const hasModel = (key: string): key is ModelKey => key in MODELS;
/** Accent light per model, picked from each item's own glow. */
export const RIM: Record<ModelKey, string> = { blink: "#5BE6F2", bfury: "#FF7A2E", black_king_bar: "#E3B54A" };
