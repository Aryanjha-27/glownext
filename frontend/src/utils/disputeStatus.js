const statusClasses = {
  Open: "bg-amber-100 text-amber-800 border-amber-300",
  "Under Review": "bg-blue-100 text-blue-800 border-blue-300",
  "Waiting for Vendor": "bg-purple-100 text-purple-800 border-purple-300",
  Resolved: "bg-emerald-100 text-emerald-800 border-emerald-300",
  Rejected: "bg-slate-100 text-slate-700 border-slate-300",
  Closed: "bg-slate-100 text-slate-700 border-slate-300",
};

function getDisputeStatusClass(status) {
  return Object.hasOwn(statusClasses, status)
    ? statusClasses[status]
    : "bg-gray-100 text-gray-800 border-gray-300";
}

export { getDisputeStatusClass };
