function formatDuration(minutes = 60) {
  const value = Number(minutes) || 60;
  const hours = Math.floor(value / 60);
  const remaining = value % 60;
  if (!hours) return `${remaining} minutes`;
  if (!remaining) return `${hours} ${hours === 1 ? "hour" : "hours"}`;
  return `${hours} ${hours === 1 ? "hour" : "hours"} ${remaining} minutes`;
}

export { formatDuration };
