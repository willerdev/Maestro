from app.services.host_metrics_service import collect_host_metrics, computer_metrics_payload


def test_collect_host_metrics_reads_cpu_ram_disk_and_network():
    first = collect_host_metrics(force=True)
    second = collect_host_metrics(force=True)

    assert first["cpu_cores"] >= 1
    assert first["ram_total_mb"] > 0
    assert first["ram_used_mb"] >= 0
    assert 0 <= first["ram_percent"] <= 100
    assert first["disk_total_gb"] > 0
    assert first["net_bytes_sent"] >= 0
    assert first["net_bytes_recv"] >= 0
    assert first["hostname"]
    assert first["cpu_model"]
    assert second["cpu_cores"] == first["cpu_cores"]


def test_computer_metrics_payload_from_row():
    class Row:
        hostname = "node-a"
        platform = "Linux"
        cpu_model = "Xeon"
        cpu_cores = 4
        cpu_percent = 12.5
        ram_total_mb = 8192
        ram_used_mb = 2048
        ram_percent = 25.0
        disk_total_gb = 100.0
        disk_used_gb = 40.0
        net_bytes_sent = 1000
        net_bytes_recv = 2000
        metrics_at = None

    payload = computer_metrics_payload(Row())
    assert payload["hostname"] == "node-a"
    assert payload["cpu_cores"] == 4
    assert payload["ram_total_mb"] == 8192
    assert payload["net_bytes_recv"] == 2000
