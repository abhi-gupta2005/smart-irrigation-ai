"use client";

// Interactive farm map (Leaflet + OpenStreetMap tiles). Loaded only in the browser – see FarmMapLazy.
import "leaflet/dist/leaflet.css";
import { useEffect } from "react";
import { CircleMarker, MapContainer, TileLayer, Tooltip, useMap, useMapEvents } from "react-leaflet";

export interface MapPoint { lat: number; lon: number; label?: string }

function ClickHandler({ onPick }: { onPick?: (lat: number, lon: number) => void }) {
  useMapEvents({ click: (event) => onPick?.(Number(event.latlng.lat.toFixed(5)), Number(event.latlng.lng.toFixed(5))) });
  return null;
}

function Recenter({ lat, lon }: { lat: number; lon: number }) {
  const map = useMap();
  useEffect(() => { map.setView([lat, lon], Math.max(map.getZoom(), 12)); }, [lat, lon, map]);
  return null;
}

export default function FarmMap({ points, onPick, height = 280 }: { points: MapPoint[]; onPick?: (lat: number, lon: number) => void; height?: number }) {
  const center = points[0] ?? { lat: 22.5, lon: 79.0 };  // India overview when no location is set
  return (
    <MapContainer center={[center.lat, center.lon]} zoom={points.length ? 13 : 4} style={{ height, width: "100%" }} scrollWheelZoom={false}>
      <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
      {points.map((point) => (
        <CircleMarker key={`${point.lat},${point.lon},${point.label ?? ""}`} center={[point.lat, point.lon]} radius={9}
          pathOptions={{ color: "#ffffff", weight: 2, fillColor: "#1f7a4d", fillOpacity: 1 }}>
          {point.label && <Tooltip direction="top" offset={[0, -8]}>{point.label}</Tooltip>}
        </CircleMarker>
      ))}
      {onPick && <ClickHandler onPick={onPick} />}
      {points.length === 1 && <Recenter lat={points[0].lat} lon={points[0].lon} />}
    </MapContainer>
  );
}
