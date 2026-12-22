"use client";

import { motion } from "motion/react";
import { useId } from "react";

/** Hand-drawn baby asleep on a crescent moon. Rocks and breathes gently. */
export function SleepingBaby({ className = "" }: { className?: string }) {
  const id = useId().replace(/:/g, "");
  return (
    <motion.svg
      viewBox="0 0 220 220"
      className={className}
      role="img"
      aria-label="A baby sleeping peacefully on a crescent moon"
      animate={{ rotate: [-3, 3, -3], y: [0, -6, 0] }}
      transition={{ duration: 7, repeat: Infinity, ease: "easeInOut" }}
      style={{ originX: 0.5, originY: 0.75 }}
    >
      <defs>
        <linearGradient id={`moon-${id}`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#FFE2C4" />
          <stop offset="55%" stopColor="#F9C79B" />
          <stop offset="100%" stopColor="#EE9F72" />
        </linearGradient>
        <radialGradient id={`skin-${id}`} cx="40%" cy="35%" r="70%">
          <stop offset="0%" stopColor="#FFE3CF" />
          <stop offset="100%" stopColor="#F0B793" />
        </radialGradient>
        <linearGradient id={`hat-${id}`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#F6B3C4" />
          <stop offset="100%" stopColor="#E58BA6" />
        </linearGradient>
        <linearGradient id={`wrap-${id}`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#FBD3DD" />
          <stop offset="100%" stopColor="#EFA2B6" />
        </linearGradient>
        <mask id={`crescent-${id}`}>
          <rect width="220" height="220" fill="white" />
          <circle cx="146" cy="70" r="74" fill="black" />
        </mask>
        <filter id={`soft-${id}`} x="-20%" y="-20%" width="140%" height="140%">
          <feDropShadow dx="0" dy="6" stdDeviation="6" floodColor="#B8506E" floodOpacity="0.25" />
        </filter>
      </defs>

      {/* crescent moon */}
      <g filter={`url(#soft-${id})`}>
        <circle cx="104" cy="112" r="88" fill={`url(#moon-${id})`} mask={`url(#crescent-${id})`} />
      </g>
      <circle cx="58" cy="150" r="5" fill="#fff" opacity=".35" />
      <circle cx="44" cy="120" r="3" fill="#fff" opacity=".35" />

      {/* swaddled body, gently breathing */}
      <motion.g animate={{ scaleY: [1, 1.04, 1] }} transition={{ duration: 3.2, repeat: Infinity, ease: "easeInOut" }} style={{ originX: 0.6, originY: 0.8 }}>
        <path d="M92 150 C 96 124, 150 116, 176 132 C 192 142, 186 166, 160 170 C 130 175, 98 172, 92 150 Z" fill={`url(#wrap-${id})`} />
        <path d="M118 136 C 132 146, 150 150, 172 146" stroke="#fff" strokeOpacity=".6" strokeWidth="3" fill="none" strokeLinecap="round" />
        <circle cx="178" cy="150" r="9" fill={`url(#skin-${id})`} />
      </motion.g>

      {/* head */}
      <circle cx="92" cy="128" r="30" fill={`url(#skin-${id})`} />
      {/* beanie */}
      <path d="M62 124 C 62 96, 112 88, 122 118 C 108 110, 80 110, 62 124 Z" fill={`url(#hat-${id})`} />
      <path d="M64 121 C 80 110, 106 108, 121 117" stroke="#D9708F" strokeWidth="5" fill="none" strokeLinecap="round" />
      <circle cx="74" cy="98" r="7" fill="#F6B3C4" />
      <circle cx="108" cy="99" r="7" fill="#F6B3C4" />
      {/* closed eyes, cheeks, smile */}
      <path d="M78 133 q 6 5 12 0" stroke="#6D3B2E" strokeWidth="2.4" fill="none" strokeLinecap="round" />
      <path d="M98 134 q 6 5 12 0" stroke="#6D3B2E" strokeWidth="2.4" fill="none" strokeLinecap="round" />
      <ellipse cx="80" cy="143" rx="6" ry="3.5" fill="#F4978E" opacity=".55" />
      <ellipse cx="111" cy="144" rx="6" ry="3.5" fill="#F4978E" opacity=".55" />
      <path d="M92 147 q 3 2.5 6 0" stroke="#B5615A" strokeWidth="2" fill="none" strokeLinecap="round" />
      {/* tiny hand near the cheek */}
      <circle cx="116" cy="152" r="7" fill={`url(#skin-${id})`} />
    </motion.svg>
  );
}
