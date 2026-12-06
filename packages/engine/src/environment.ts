import { Color, Vector3 } from 'three';

const rad = Math.PI / 180;

/** Approximate solar direction in the scene's east, up, south axes. */
export function solarDirection(lon: number, lat: number, now: number): Vector3 {
  const days = now / 86400000 - 10957.5; // days since J2000 noon
  const anomaly = (357.529 + 0.98560028 * days) * rad;
  const longitude = (280.459 + 0.98564736 * days
    + 1.915 * Math.sin(anomaly) + 0.020 * Math.sin(2 * anomaly)) * rad;
  const tilt = 23.439 * rad;
  const declination = Math.asin(Math.sin(tilt) * Math.sin(longitude));
  const ascension = Math.atan2(Math.cos(tilt) * Math.sin(longitude), Math.cos(longitude));
  const hour = (280.460618 + 360.985647366 * days + lon) * rad - ascension;
  const meridian = Math.cos(declination) * Math.cos(hour);
  const latitude = lat * rad;
  return new Vector3(
    -Math.cos(declination) * Math.sin(hour),
    Math.sin(latitude) * Math.sin(declination) + Math.cos(latitude) * meridian,
    Math.sin(latitude) * meridian - Math.cos(latitude) * Math.sin(declination),
  );
}

/**
 * 환경 모드 (FR-06-2).
 * - 'live': 보는 곳의 지금(또는 주소의 ?time=) 태양 위치·그림자, 실제 날씨(구름·안개), 가로등 점등
 * - 'neutral': 시각·날씨와 무관한 한낮 기본 조명 — 그림자·날씨 안개·가로등 없음 (지도를 읽기 쉽게)
 */
export type EnvironmentMode = 'live' | 'neutral';

/** 장면의 하늘·햇빛·주변광 */
export interface SceneLook {
  sky: Color;
  /** 해 쪽을 가리키는 단위 벡터 (동, 위, 남) */
  sunDirection: Vector3;
  sunIntensity: number;
  sunColor: string;
  ambientIntensity: number;
  castShadow: boolean;
}

/** 기본 조명의 해: 남남동(방위각 150°), 고도 50° — 건물 벽면이 면마다 다른 밝기로 보이게 */
const NEUTRAL_SUN = (() => {
  const alt = 50 * rad;
  const az = 150 * rad;
  return new Vector3(Math.cos(alt) * Math.sin(az), Math.sin(alt), -Math.cos(alt) * Math.cos(az));
})();

/** 모드·위치·시각·구름 양(0~1)에 따른 조명. 'neutral' 이면 시각과 구름은 쓰지 않는다. */
export function sceneLook(mode: EnvironmentMode, lon: number, lat: number, now: number, cloud = 0): SceneLook {
  if (mode === 'neutral') {
    return {
      sky: new Color('#dde6ef'), sunDirection: NEUTRAL_SUN.clone(), sunIntensity: 2,
      sunColor: '#fff6e8', ambientIntensity: 1.6, castShadow: false,
    };
  }
  const direction = solarDirection(lon, lat, now);
  const daylight = Math.min(1, Math.max(0, (direction.y + 0.1) / 0.35));
  const sky = new Color('#202b40').lerp(new Color('#a7d2ef').lerp(new Color('#adb5bd'), cloud), daylight);
  const sunIntensity = Math.min(1, Math.max(0, direction.y * 9)) * 2.4 * (1 - cloud * 0.93);
  return {
    sky, sunDirection: direction, sunIntensity,
    sunColor: direction.y < 0.18 ? '#ffbd87' : '#fff6e8',
    ambientIntensity: 0.38 + daylight * 1.15,
    castShadow: sunIntensity > 0,
  };
}

/** 일출·일몰: 해의 윗부분이 지평선에 닿는 고도 (대기 굴절 포함, 한국천문연구원 출몰시각과 같은 정의) */
const RISE_SET_ALTITUDE_SIN = Math.sin(-0.833 * rad);

/** 가로등 점등 규칙 (ADR-0016): 일몰 15분 전에 켜고, 일출 15분 뒤에 끈다. */
export const LIGHTS_ON_BEFORE_SUNSET_MIN = 15;
export const LIGHTS_OFF_AFTER_SUNRISE_MIN = 15;

/** 해가 진 뒤(일몰 ~ 다음 일출)인지 */
export function sunIsDown(lon: number, lat: number, now: number): boolean {
  return solarDirection(lon, lat, now).y < RISE_SET_ALTITUDE_SIN;
}

/**
 * 가로등·보안등이 켜져 있는지. [일몰 − 15분, 일출 + 15분] 안이면 켜져 있다.
 * 밤은 몇 시간짜리 구간이므로 "15분 뒤가 해진 뒤" 또는 "15분 전이 해뜨기 전"이면 그 구간 안이다.
 */
export function streetlightsOn(lon: number, lat: number, now: number): boolean {
  return sunIsDown(lon, lat, now + LIGHTS_ON_BEFORE_SUNSET_MIN * 60000)
    || sunIsDown(lon, lat, now - LIGHTS_OFF_AFTER_SUNRISE_MIN * 60000);
}

/** 다음에 켜지거나 꺼지는 시각 (ms). 10분 간격으로 찾은 뒤 1초까지 좁힌다. 36시간 안에 없으면 null (극지방). */
export function nextLightingChange(lon: number, lat: number, now: number): number | null {
  const on = streetlightsOn(lon, lat, now);
  const step = 10 * 60000;
  for (let t = now + step; t <= now + 36 * 3600000; t += step) {
    if (streetlightsOn(lon, lat, t) === on) continue;
    let [lo, hi] = [t - step, t];
    while (hi - lo > 1000) {
      const mid = (lo + hi) / 2;
      if (streetlightsOn(lon, lat, mid) === on) lo = mid;
      else hi = mid;
    }
    return hi;
  }
  return null;
}

function condition(code: number): string {
  if (code <= 3) return ['맑음', '대체로 맑음', '구름 조금', '흐림'][code] ?? '흐림';
  if (code <= 48) return '안개';
  if (code <= 57) return '이슬비';
  if (code <= 67) return '비';
  if (code <= 77 || code === 85 || code === 86) return '눈';
  return code >= 95 ? '뇌우' : '소나기';
}

export async function currentWeather(lon: number, lat: number, signal: AbortSignal) {
  const url = new URL('https://api.open-meteo.com/v1/forecast');
  url.search = new URLSearchParams({
    longitude: lon.toFixed(2), latitude: lat.toFixed(2),
    current: 'temperature_2m,weather_code,cloud_cover',
  }).toString();
  const response = await fetch(url, { signal });
  if (!response.ok) throw new Error('weather unavailable');
  const { current } = await response.json();
  if (![current?.temperature_2m, current?.weather_code, current?.cloud_cover].every(Number.isFinite)) {
    throw new Error('incomplete weather');
  }
  return {
    label: condition(current.weather_code) + ' · ' + Math.round(current.temperature_2m) + '°C',
    cloud: Math.max(0, Math.min(1, current.cloud_cover / 100)),
    fog: current.weather_code === 45 || current.weather_code === 48,
  };
}
