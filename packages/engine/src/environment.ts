import { Vector3 } from 'three';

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
