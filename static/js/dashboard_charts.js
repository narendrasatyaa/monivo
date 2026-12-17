/* Monivo - Theme-aware Chart.js initializers (Light & Dark mode) */
(function () {
    "use strict";

    function isDarkMode() {
        return document.documentElement.classList.contains("dark");
    }

    function palette() {
        const dark = isDarkMode();
        return {
            text: dark ? "#a1a1aa" : "#52525b",
            grid: dark ? "rgba(63, 63, 70, 0.45)" : "rgba(228, 228, 231, 0.85)",
            tooltipBg: dark ? "#18181b" : "#09090b",
            tooltipBorder: dark ? "#3f3f46" : "#27272a",
            green: "#10b981",
            greenFill: dark ? "rgba(16, 185, 129, 0.14)" : "rgba(16, 185, 129, 0.12)",
            amber: "#f59e0b",
            amberFill: dark ? "rgba(245, 158, 11, 0.14)" : "rgba(245, 158, 11, 0.12)",
            red: "#ef4444",
            redFill: dark ? "rgba(239, 68, 68, 0.16)" : "rgba(239, 68, 68, 0.14)",
            slate: dark ? "#e4e4e7" : "#18181b",
            slateFill: dark ? "rgba(228, 228, 231, 0.10)" : "rgba(24, 24, 27, 0.08)",
            muted: dark ? "#71717a" : "#71717a",
        };
    }

    function baseOptions(yConfig) {
        const c = palette();
        return {
            responsive: true,
            maintainAspectRatio: false,
            interaction: { mode: "index", intersect: false },
            plugins: {
                legend: {
                    display: true,
                    position: "top",
                    align: "end",
                    labels: {
                        color: c.text,
                        boxWidth: 8,
                        boxHeight: 8,
                        usePointStyle: true,
                        pointStyle: "circle",
                        font: { size: 11 },
                    },
                },
                tooltip: {
                    backgroundColor: c.tooltipBg,
                    borderColor: c.tooltipBorder,
                    borderWidth: 1,
                    titleColor: "#fafafa",
                    bodyColor: "#e4e4e7",
                    padding: 10,
                    cornerRadius: 6,
                },
            },
            scales: {
                x: {
                    grid: { display: false },
                    ticks: { color: c.text, font: { size: 10 }, maxRotation: 0, autoSkip: true, maxTicksLimit: 8 },
                },
                y: Object.assign(
                    {
                        grid: { color: c.grid },
                        border: { display: false },
                        ticks: { color: c.text, font: { size: 10 } },
                    },
                    yConfig || {}
                ),
            },
        };
    }

    function parseScriptJson(id) {
        const el = document.getElementById(id);
        if (!el) return null;
        try {
            return JSON.parse(el.textContent);
        } catch (_err) {
            return null;
        }
    }

    function renderAllCharts() {
        if (typeof window.Chart === "undefined") return;
        const c = palette();

        // 1. Main Dashboard charts
        const dashData = parseScriptJson("dm-dashboard-charts-data");
        if (dashData) {
            const uptimeCanvas = document.getElementById("dmChartUptime");
            if (uptimeCanvas && dashData.website_labels.length > 0) {
                new window.Chart(uptimeCanvas, {
                    type: "line",
                    data: {
                        labels: dashData.website_labels,
                        datasets: [
                            {
                                label: "Uptime (%)",
                                data: dashData.uptime_series,
                                borderColor: c.green,
                                backgroundColor: c.greenFill,
                                borderWidth: 2,
                                tension: 0.25,
                                fill: true,
                                pointRadius: 2,
                            },
                        ],
                    },
                    options: baseOptions({ min: 0, max: 100 }),
                });
            }

            const respCanvas = document.getElementById("dmChartResponse");
            if (respCanvas && dashData.website_labels.length > 0) {
                new window.Chart(respCanvas, {
                    type: "line",
                    data: {
                        labels: dashData.website_labels,
                        datasets: [
                            {
                                label: "Avg Response (ms)",
                                data: dashData.response_series,
                                borderColor: c.slate,
                                backgroundColor: c.slateFill,
                                borderWidth: 2,
                                tension: 0.25,
                                fill: true,
                                pointRadius: 2,
                            },
                        ],
                    },
                    options: baseOptions({ beginAtZero: true }),
                });
            }

            const availCanvas = document.getElementById("dmChartAvailability");
            if (availCanvas && dashData.website_labels.length > 0) {
                new window.Chart(availCanvas, {
                    type: "bar",
                    data: {
                        labels: dashData.website_labels,
                        datasets: [
                            {
                                label: "Successful Checks",
                                data: dashData.up_counts,
                                backgroundColor: c.green,
                                borderRadius: 3,
                            },
                            {
                                label: "Failed Checks",
                                data: dashData.down_counts,
                                backgroundColor: c.red,
                                borderRadius: 3,
                            },
                        ],
                    },
                    options: baseOptions({ beginAtZero: true, stacked: true }),
                });
            }

            const srvCanvas = document.getElementById("dmChartServerResources");
            if (srvCanvas && dashData.server_labels.length > 0) {
                new window.Chart(srvCanvas, {
                    type: "line",
                    data: {
                        labels: dashData.server_labels,
                        datasets: [
                            {
                                label: "Disk (%)",
                                data: dashData.disk_series,
                                borderColor: c.slate,
                                borderWidth: 2,
                                tension: 0.25,
                                pointRadius: 2,
                                spanGaps: true,
                            },
                            {
                                label: "Memory (%)",
                                data: dashData.memory_series,
                                borderColor: c.amber,
                                borderWidth: 2,
                                tension: 0.25,
                                pointRadius: 2,
                                spanGaps: true,
                            },
                        ],
                    },
                    options: baseOptions({ min: 0, max: 100 }),
                });
            }
        }

        // 2. Website Detail charts
        const siteData = parseScriptJson("dm-website-chart-data");
        if (siteData && siteData.labels.length > 0) {
            const siteResp = document.getElementById("dmWebsiteResponseChart");
            if (siteResp) {
                new window.Chart(siteResp, {
                    type: "line",
                    data: {
                        labels: siteData.labels,
                        datasets: [
                            {
                                label: "Response Time (ms)",
                                data: siteData.response_ms,
                                borderColor: c.slate,
                                backgroundColor: c.slateFill,
                                borderWidth: 2,
                                tension: 0.25,
                                fill: true,
                                pointRadius: 2,
                            },
                        ],
                    },
                    options: baseOptions({ beginAtZero: true }),
                });
            }

            const siteUptime = document.getElementById("dmWebsiteUptimeChart");
            if (siteUptime) {
                new window.Chart(siteUptime, {
                    type: "bar",
                    data: {
                        labels: siteData.labels,
                        datasets: [
                            {
                                label: "Availability (%)",
                                data: siteData.uptime,
                                backgroundColor: siteData.uptime.map(function (v) {
                                    return v >= 100 ? c.green : c.red;
                                }),
                                borderRadius: 2,
                            },
                        ],
                    },
                    options: baseOptions({ min: 0, max: 100 }),
                });
            }
        }

        // 3. Server Detail chart
        const serverData = parseScriptJson("dm-server-chart-data");
        if (serverData && serverData.labels.length > 0) {
            const serverRes = document.getElementById("dmServerDetailChart");
            if (serverRes) {
                new window.Chart(serverRes, {
                    type: "line",
                    data: {
                        labels: serverData.labels,
                        datasets: [
                            {
                                label: "Disk (%)",
                                data: serverData.disk,
                                borderColor: c.slate,
                                borderWidth: 2,
                                tension: 0.25,
                                pointRadius: 2,
                                spanGaps: true,
                            },
                            {
                                label: "Memory (%)",
                                data: serverData.memory,
                                borderColor: c.amber,
                                borderWidth: 2,
                                tension: 0.25,
                                pointRadius: 2,
                                spanGaps: true,
                            },
                        ],
                    },
                    options: baseOptions({ min: 0, max: 100 }),
                });
            }
        }
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", renderAllCharts);
    } else {
        renderAllCharts();
    }
})();
