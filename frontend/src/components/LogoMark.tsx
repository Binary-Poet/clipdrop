/**
 * ClipDrop 标记：圆角荧光绿底 + 黑色下载箭头。
 * 几何与 scripts/gen-icons.mjs 生成的 favicon.svg / PNG 图标保持一致。
 */
export function LogoMark({ className = 'h-7 w-7' }: { className?: string }) {
  return (
    <svg
      className={className}
      viewBox="0 0 512 512"
      role="img"
      aria-hidden="true"
      focusable="false"
      xmlns="http://www.w3.org/2000/svg"
    >
      <rect width="512" height="512" rx="112" fill="#B9F36B" />
      <g
        fill="none"
        stroke="#000000"
        strokeLinecap="round"
        transform="translate(256 256) scale(0.88) translate(-256 -256)"
      >
        <path d="M256 132V300" strokeWidth="52" />
        <path d="M184 228L256 300L328 228" strokeWidth="52" />
        <path d="M150 386H362" strokeWidth="40" />
      </g>
    </svg>
  );
}
