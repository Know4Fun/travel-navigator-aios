import React, { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import { RouteWaypoint, SolvedPlan } from '../types/travel';

interface InteractiveMapTabProps {
  solvedPlan: SolvedPlan;
  focusedWaypoint: RouteWaypoint | null;
}

export const InteractiveMapTab: React.FC<InteractiveMapTabProps> = ({
  solvedPlan,
  focusedWaypoint,
}) => {
  const [selectedDay, setSelectedDay] = useState<number | 'all'>('all');
  const mapContainerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);

  const filtered =
    selectedDay === 'all'
      ? solvedPlan.waypoints
      : solvedPlan.waypoints.filter((w) => w.day_index === selectedDay);

  useEffect(() => {
    if (!mapContainerRef.current) return;
    if (mapRef.current) {
      mapRef.current.remove();
      mapRef.current = null;
    }

    const map = L.map(mapContainerRef.current, { zoomControl: true });
    mapRef.current = map;

    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap contributors',
      maxZoom: 18,
    }).addTo(map);

    const pts: L.LatLngTuple[] = filtered.map((w) => [w.lat, w.lng]);
    if (pts.length > 0) {
      L.polyline(pts, {
        color: '#1F3B2C',
        weight: 3.5,
        dashArray: '7 5',
        opacity: 0.88,
      }).addTo(map);

      filtered.forEach((wp) => {
        const cls =
          wp.category === 'stay'
            ? 'tn-pin tn-pin-stay'
            : wp.category === 'dining'
              ? 'tn-pin tn-pin-dining'
              : 'tn-pin';
        const icon = L.divIcon({
          className: '',
          html: `<div class="${cls}">${wp.order}</div>`,
          iconSize: [26, 26],
          iconAnchor: [13, 13],
        });
        L.marker([wp.lat, wp.lng], { icon })
          .bindPopup(
            `<div style="min-width:160px"><b>${wp.name}</b><br/>Day ${wp.day_index} · ${wp.time_range}<br/>费用: ¥${wp.cost_cny} · 来源: ${wp.provider}</div>`
          )
          .addTo(map);
      });

      map.fitBounds(L.latLngBounds(pts), { padding: [36, 36], maxZoom: 13 });
    } else {
      map.setView([39.9042, 116.4074], 5);
    }

    setTimeout(() => map.invalidateSize(), 150);

    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, [filtered]);

  useEffect(() => {
    if (focusedWaypoint && mapRef.current) {
      mapRef.current.setView([focusedWaypoint.lat, focusedWaypoint.lng], 14, { animate: true });
    }
  }, [focusedWaypoint]);

  return (
    <div className="flex flex-col h-full p-4 gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            onClick={() => setSelectedDay('all')}
            className={`px-3 py-1 rounded-full text-[12px] font-medium border ${
              selectedDay === 'all'
                ? 'bg-forest-700 text-white border-forest-700'
                : 'bg-white text-stone-600 border-linen-200 hover:bg-linen-50'
            }`}
          >
            全部行程 ({solvedPlan.waypoints.length} 点)
          </button>
          {solvedPlan.days.map((d) => (
            <button
              key={d.day_index}
              onClick={() => setSelectedDay(d.day_index)}
              className={`px-3 py-1 rounded-full text-[12px] font-medium border ${
                selectedDay === d.day_index
                  ? 'bg-forest-700 text-white border-forest-700'
                  : 'bg-white text-stone-600 border-linen-200 hover:bg-linen-50'
              }`}
            >
              Day {d.day_index} · {d.city}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-3 text-[11.5px] text-stone-500">
          <span className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-full bg-forest-700" /> 景点/起点
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-full bg-teal-700" /> 餐饮
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-full bg-amber-700" /> 住宿
          </span>
        </div>
      </div>

      <div className="flex-1 min-h-[380px] rounded-2xl overflow-hidden border border-linen-200 bg-linen-100">
        <div ref={mapContainerRef} className="w-full h-full z-0" />
      </div>
    </div>
  );
};
