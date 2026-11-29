// An orthographic camera renders the same 3D character for every pose and expression.
const vertexSource = `
attribute vec2 aPosition;
varying vec2 vPosition;
void main() {
  vPosition = aPosition;
  gl_Position = vec4(aPosition, 0.0, 1.0);
}
`;

const fragmentSource = `
precision highp float;
varying vec2 vPosition;
uniform vec2 uOrbit;
uniform vec2 uExpression;
uniform float uBob;
uniform float uFlat;

const vec3 peach = vec3(255.0, 227.0, 211.0) / 255.0;
const vec3 pink = vec3(255.0, 122.0, 168.0) / 255.0;
const vec3 yellow = vec3(255.0, 210.0, 63.0) / 255.0;
const vec3 green = vec3(92.0, 191.0, 122.0) / 255.0;
const vec3 rose = vec3(0.54, 0.23, 0.29);
const vec3 eyeColor = vec3(0.32, 0.15, 0.20);
const vec3 bloomCenter = vec3(0.0, -0.065, 0.0);
const vec3 faceCenter = vec3(0.0, -0.065, 0.110);
const vec3 faceSize = vec3(0.414, 0.405, 0.255);

vec3 ray, origin, light;
vec3 normal, color;
float closest = 100.0;

mat2 rotate(float angle) {
  float s = sin(angle), c = cos(angle);
  return mat2(c, s, -s, c);
}

bool ellipsoid(vec3 start, vec3 dir, vec3 size, out float t, out vec3 n) {
  vec3 o = start / size, d = dir / size;
  float a = dot(d, d), b = dot(o, d);
  float discriminant = b * b - a * (dot(o, o) - 1.0);
  if (discriminant < 0.0) return false;
  t = (-b - sqrt(discriminant)) / a;
  if (t >= closest) return false;
  n = normalize((o + d * t) / size);
  return true;
}

float curve(vec2 p, float width, float depth, float weight) {
  float radius = (width * width + depth * depth) / (2.0 * depth);
  float centerY = radius - depth;
  vec2 radial = p - vec2(0.0, centerY);
  float distance = abs(radial.x) * centerY <= -radial.y * width
    ? abs(length(radial) - radius)
    : length(vec2(abs(p.x) - width, p.y));
  return 1.0 - smoothstep(weight - 0.002, weight + 0.002, distance);
}

void face() {
  float t;
  vec3 n;
  if (!ellipsoid(origin - faceCenter, ray, faceSize, t, n)) return;
  closest = t;
  normal = n;
  vec3 p = origin + t * ray - faceCenter;
  color = peach;
  if (uFlat < 0.5) {
    color = mix(vec3(1.0, 0.75, 0.62), peach, smoothstep(-0.90, 0.29, n.y + 0.25 * n.z));
    float edge = smoothstep(0.66, 1.0, length(p.xy / faceSize.xy));
    color = mix(color, yellow, 0.20 * edge);
  }
  if (p.z < 0.0) return;
  vec2 mirrored = vec2(abs(p.x), p.y);
  vec2 cheeks = (mirrored - vec2(0.235, -0.117)) / vec2(0.081, 0.052);
  float blush = uFlat > 0.5 ? 0.62 * (1.0 - smoothstep(0.71, 1.0, length(cheeks)))
                           : 0.62 * exp(-1.6 * dot(cheeks, cheeks));
  color = mix(color, vec3(0.99, 0.52, 0.59), blush);

  float closed = uExpression.x;
  vec2 eye = mirrored - vec2(0.142, -0.015);
  vec2 eyeSize = vec2(mix(0.043, 0.056, uFlat), mix(0.054, 0.011, closed));
  float pupil = 1.0 - smoothstep(0.92, 1.06, length(eye / eyeSize));
  float lid = curve(rotate(0.09) * eye, 0.057, 0.022, 0.012);
  float blink = smoothstep(0.42, 0.81, closed);
  vec2 glint = vec2(p.x - sign(p.x) * 0.142, eye.y) - vec2(-0.013, 0.017);
  float sparkle = (1.0 - smoothstep(0.009, 0.013, length(glint))) * (1.0 - uFlat);
  color = mix(color, mix(eyeColor, vec3(1.0, 0.99, 0.97), sparkle * (1.0 - closed)), mix(pupil, lid, blink));

  float opening = uExpression.y;
  float smile = curve(p.xy - vec2(0.0, -0.129), 0.079, 0.035, mix(0.012, 0.019, uFlat));
  vec2 mouth = (p.xy - vec2(0.0, -0.15)) / vec2(mix(0.069, 0.051, opening), mix(0.015, 0.066, opening));
  float oval = 1.0 - smoothstep(0.95, 1.04, length(mouth));
  vec3 mouthColor = mix(vec3(0.42, 0.15, 0.22), vec3(0.61, 0.27, 0.34), smoothstep(-0.95, 0.1, -mouth.y));
  color = mix(color, mix(rose, mouthColor, opening), mix(smile, oval, smoothstep(0.07, 0.52, opening)));
}

void greenery(vec3 center, vec3 size, float tilt) {
  vec3 o = origin - center, d = ray;
  mat2 rotation = rotate(-tilt);
  o.xy = rotation * o.xy;
  d.xy = rotation * d.xy;
  float t;
  vec3 n;
  if (!ellipsoid(o, d, size, t, n)) return;
  closest = t;
  n.xy = rotate(tilt) * n.xy;
  normal = n;
  color = green;
  if (uFlat < 0.5) {
    float tip = smoothstep(-0.10, 0.12, (o + t * d).x * sign(tilt));
    color = mix(vec3(0.29, 0.63, 0.39), green, tip);
  }
}

void petals() {
  vec3 o = origin - bloomCenter;
  mat2 curl = rotate(0.12);
  float t;
  vec3 n;
  for (int i = 0; i < 5; i++) {
    float turn = float(i) * 1.256637;
    mat2 radial = rotate(-turn);
    vec3 start = vec3(radial * o.xy - vec2(0.0, 0.468), o.z + 0.012);
    vec3 dir = vec3(radial * ray.xy, ray.z);
    start.yz = curl * start.yz;
    dir.yz = curl * dir.yz;
    if (ellipsoid(start, dir, vec3(0.286, 0.340, 0.176), t, n)) {
      closest = t;
      n.yz = rotate(-0.12) * n.yz;
      n.xy = rotate(turn) * n.xy;
      normal = n;
      color = pink;
      if (uFlat < 0.5) {
        float tip = (start + t * dir).y;
        color = mix(vec3(0.83, 0.28, 0.46), pink, smoothstep(-0.26, 0.14, tip));
        color = mix(color, vec3(1.0, 0.66, 0.77), 0.35 * smoothstep(0.04, 0.34, tip));
      }
    }
  }
}

vec3 toModel(vec3 p) {
  p.yz = rotate(uOrbit.y) * p.yz;
  p.xz = rotate(-uOrbit.x) * p.xz;
  return p;
}

void main() {
  vec2 plane = vPosition * mix(0.99, 0.92, uFlat);
  plane.y -= uBob;
  origin = toModel(vec3(plane, 3.0));
  ray = toModel(vec3(0.0, 0.0, -1.0));
  light = toModel(normalize(vec3(-0.54, 0.68, 0.66)));
  face();
  petals();
  greenery(bloomCenter - vec3(0.0, 0.0, 0.125), vec3(0.299, 0.291, 0.157), 0.0);
  greenery(vec3(-0.160, 0.724, -0.113), vec3(0.141, 0.067, 0.067), -0.45);
  greenery(vec3(0.160, 0.724, -0.113), vec3(0.141, 0.067, 0.067), 0.45);
  if (closest > 90.0) {
    gl_FragColor = vec4(0.0);
    return;
  }
  float diffuse = max(0.0, dot(normal, light));
  float rim = pow(1.0 - max(0.0, dot(normal, -ray)), 3.0);
  float highlight = pow(max(0.0, dot(normal, normalize(light - ray))), 23.0);
  vec3 shaded = color * (0.89 + 0.11 * diffuse) + vec3(1.0, 0.84, 0.76) * (0.085 * highlight + 0.033 * rim);
  gl_FragColor = vec4(mix(shaded, color, uFlat), 1.0);
}
`;

export function createBlossomRenderer() {
  const canvas = document.createElement('canvas');
  const gl = canvas.getContext('webgl', { alpha: true, premultipliedAlpha: false, depth: false, antialias: false });
  if (!gl) return null;
  const program = gl.createProgram();
  const shaders = [[gl.VERTEX_SHADER, vertexSource], [gl.FRAGMENT_SHADER, fragmentSource]].map(([type, source]) => {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
    return shader;
  });
  gl.linkProgram(program);
  for (const shader of shaders) {
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
      throw new Error(gl.getShaderInfoLog(shader));
    }
    gl.deleteShader(shader);
  }
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program));
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const position = gl.getAttribLocation(program, 'aPosition');
  gl.vertexAttribPointer(position, 2, gl.FLOAT, false, 0, 0);
  gl.enableVertexAttribArray(position);
  const orbit = gl.getUniformLocation(program, 'uOrbit');
  const expression = gl.getUniformLocation(program, 'uExpression');
  const bob = gl.getUniformLocation(program, 'uBob');
  const flat = gl.getUniformLocation(program, 'uFlat');
  return {
    canvas,
    draw(size, { yaw = 0, pitch = 0, closed = 0, opening = 0, lift = 0, icon = false } = {}) {
      if (canvas.width < size || canvas.height < size) {
        canvas.width = canvas.height = size;
      }
      // Draw into the upper-left square so avatars can share a buffer at different sizes.
      gl.viewport(0, canvas.height - size, size, size);
      gl.uniform2f(orbit, yaw, pitch);
      gl.uniform2f(expression, closed, opening);
      gl.uniform1f(bob, lift);
      gl.uniform1f(flat, Number(icon));
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    },
  };
}
