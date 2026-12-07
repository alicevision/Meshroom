.pragma library

// Status of an entry of MeshroomApp.recentProjects.projects, shared by the project card and the project panel

const labels = {
    "notComputed": "Not computed",
    "partial": "Partially computed",
    "computed": "Computed",
    "scheduled": "Scheduled",
    "running": "Running",
    "failed": "Failed",
    "unknown": "Unreadable file",
    "missing": "File missing"
}

// FileStatus of the project file: MISSING is 0, ERROR is 2
function fileExists(project) {
    return project["status"] !== 0
}

function readable(project) {
    return project["status"] !== 2
}

// Computation status (projectInfo.ProjectStatus), "missing" or "unknown" for the files that cannot be read
function status(project) {
    if (!fileExists(project))
        return "missing"
    if (!readable(project))
        return "unknown"
    return (project["info"] || {})["status"] || "unknown"
}

// Status label, with the progress of a running computation
function text(project) {
    const info = project["info"] || {}
    const s = status(project)
    if (s === "running")
        return (info["onFarm"] ? "On farm" : "Running") + " · " + Math.floor(info["progress"] * 100) + "%"
    if (s === "scheduled" && info["onFarm"])
        return "Scheduled · Farm"
    return labels[s]
}

// Modification date: "Today, 10:42", "Yesterday", "Oct 14" or "Oct 14, 2025"
function dateText(ms) {
    if (!ms)
        return ""
    const date = new Date(ms)
    const today = new Date()
    const days = Math.round((new Date(today.toDateString()) - new Date(date.toDateString())) / 86400000)
    if (days === 0)
        return "Today, " + Qt.formatTime(date, "hh:mm")
    if (days === 1)
        return "Yesterday"
    return Qt.formatDate(date, date.getFullYear() === today.getFullYear() ? "MMM d" : "MMM d, yyyy")
}
