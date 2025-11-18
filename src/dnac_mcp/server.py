import os
import httpx
import time
import warnings
from typing import Optional, List, Dict, Any
from mcp.server.fastmcp import FastMCP

# Suppress urllib3 warnings for self-signed certificates
warnings.filterwarnings("ignore", message="Unverified HTTPS request")

mcp = FastMCP("dnac-wireless-server")

class DNACClient:
    def __init__(self):
        self.base_url = os.getenv("DNAC_BASE_URL")
        self.username = os.getenv("DNAC_USERNAME")
        self.password = os.getenv("DNAC_PASSWORD")

        if not all([self.base_url, self.username, self.password]):
            raise ValueError("Missing environment variables: DNAC_BASE_URL, DNAC_USERNAME, or DNAC_PASSWORD")

        self.base_url = self.base_url.rstrip("/")
        if not self.base_url.startswith("http"):
            self.base_url = f"https://{self.base_url}"

        self.token = None
        self.client = httpx.AsyncClient(verify=False, timeout=60.0)

    async def _authenticate(self):
        auth_url = f"{self.base_url}/dna/system/api/v1/auth/token"
        response = await self.client.post(auth_url, auth=(self.username, self.password))
        response.raise_for_status()
        self.token = response.json()["Token"]

    async def get(self, endpoint: str, params: dict = None) -> Dict[str, Any]:
        if not self.token:
            await self._authenticate()

        headers = {"X-Auth-Token": self.token, "Content-Type": "application/json"}
        url = f"{self.base_url}{endpoint}"

        try:
            response = await self.client.get(url, headers=headers, params=params)
            if response.status_code == 401:
                await self._authenticate()
                headers["X-Auth-Token"] = self.token
                response = await self.client.get(url, headers=headers, params=params)

            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as e:
            return {"error": str(e), "details": e.response.text}

dnac = DNACClient()

# --- Helper Functions for ID Resolution ---

async def resolve_site_id(site_name_pattern: str) -> Optional[str]:
    """Finds a siteId based on a name search."""
    # Get all sites (lightweight call)
    data = await dnac.get("/dna/intent/api/v1/site")
    if "response" not in data:
        return None

    # Simple case-insensitive match
    for site in data["response"]:
        if site_name_pattern.lower() in site["siteNameHierarchy"].lower():
            return site["id"]
    return None

async def resolve_ap_mac(ap_name: str) -> Optional[str]:
    """Finds an AP's MAC address by its hostname."""
    # Filter network devices by name
    data = await dnac.get("/dna/intent/api/v1/network-device", params={"hostname": ap_name})
    if "response" in data and len(data["response"]) > 0:
        return data["response"][0]["macAddress"]
    return None

# --- MCP Tools ---

@mcp.tool()
async def get_filtered_wireless_clients(
    building_name: Optional[str] = None,
    ap_name: Optional[str] = None,
    limit: int = 100,
    offset: int = 1,
    only_active: bool = True
) -> str:
    """
    Get a list of wireless clients with filtering options.

    Args:
        building_name: Partial name of the building (e.g., "Building 24").
        ap_name: Exact name of a specific Access Point.
        limit: Max number of results (default 100).
        offset: Starting index for pagination (default 1).
        only_active: If True, filters for clients connected in the last 15 minutes.
    """
    params = {
        "category": "wireless",
        "limit": limit,
        "offset": offset
    }

    # 1. Filter by Time (Active/Connected Only)
    if only_active:
        # Use current time in ms. Window of 15 mins ensures we don't miss slightly stale data
        # but excludes clients disconnected hours ago.
        current_time_ms = int(time.time() * 1000)
        fifteen_mins_ago = current_time_ms - (15 * 60 * 1000)
        params["startTime"] = fifteen_mins_ago
        params["endTime"] = current_time_ms

    # 2. Filter by Site/Building
    if building_name:
        site_id = await resolve_site_id(building_name)
        if not site_id:
            return f"Error: Could not find a site matching '{building_name}'."
        # Note: Some older DNAC versions interpret this as siteId, newer ones usually work automatically
        # if siteId is passed. If this fails in specific versions, we might need the site-hierarchy specific API.
        params["siteId"] = site_id

    # 3. Filter by Access Point
    if ap_name:
        # We must find the AP's MAC first, as client-detail filters by connected device MAC more reliably than name
        ap_mac = await resolve_ap_mac(ap_name)
        if not ap_mac:
            return f"Error: Could not find Access Point named '{ap_name}'."
        # While documented parameter support varies, 'associatedWlcOrApIp' or specific filtering
        # is often required. However, querying purely by AP often requires post-filtering
        # if the API version doesn't support `connectedDeviceMac`.
        # Strategy: Try generic filter, if not supported, warn user.
        # Note: 2.3.x supports filtering, but requires matching the exact field logic.
        # For robustness: We will filter this in Python if the result set is small,
        # but let's try to send it if the API allows.
        # Actually, `client-detail` doesn't strictly support `apMac` as a query param in all versions.
        # We will assume we filter the returned list for the AP if API filtering isn't applied.
        pass

    # Execute Request
    data = await dnac.get("/dna/intent/api/v1/client-detail", params=params)

    if "response" not in data or not data["response"]:
        return "No clients found matching filters."

    # Process Results
    clients = []
    for client in data["response"]:
        # Post-Filter: Double check AP Name if requested (API is sometimes fuzzy)
        connected_device = client.get("connectedDevice", [{}])[0]
        current_ap_name = connected_device.get("name", "")

        if ap_name and ap_name.lower() not in current_ap_name.lower():
            continue

        clients.append({
            "MAC": client.get("macAddress"),
            "IP": client.get("ipAddress"),
            "SSID": client.get("ssid"),
            "AP Name": current_ap_name,
            "Health": client.get("healthScore", [{}])[0].get("score", "N/A"),
            "Site": client.get("siteHierarchy"),
            "Last Updated": time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(client.get("lastUpdated", 0)/1000))
        })

    output = {
        "total_returned": len(clients),
        "limit_used": limit,
        "offset_used": offset,
        "clients": clients
    }

    if len(clients) == limit:
        output["note"] = "Limit reached. Ask for the next page (increment offset by limit)."

    return str(output)

@mcp.tool()
async def get_site_hierarchy() -> str:
    """
    Get all configured sites organized by hierarchy (root/area, buildings, floors).

    Returns a structured view of the site hierarchy with site IDs.
    """
    data = await dnac.get("/dna/intent/api/v1/site")

    if "response" not in data:
        return f"Error retrieving sites: {data.get('error', 'Unknown error')}"

    sites = data["response"]

    # Categorize by hierarchy depth (slash count)
    root_sites = []  # Global/Area (depth 0-1)
    buildings = []   # Buildings (depth 2)
    floors = []      # Floors (depth 3+)

    for site in sites:
        site_name = site.get("siteNameHierarchy", site.get("name", "Unknown"))
        site_id = site.get("id", "N/A")
        depth = site_name.count("/")

        if depth <= 1:
            root_sites.append({"name": site_name, "id": site_id, "type": "root"})
        elif depth == 2:
            buildings.append({"name": site_name, "id": site_id, "type": "building"})
        else:
            floors.append({"name": site_name, "id": site_id, "type": "floor"})

    result = {
        "total_sites": len(sites),
        "root_sites_count": len(root_sites),
        "buildings_count": len(buildings),
        "floors_count": len(floors),
        "root_sites": root_sites[:10],  # Limit to first 10
        "buildings": [{"name": b["name"].split("/")[-1], "id": b["id"]} for b in buildings[:20]],
        "sample_floors": [{"name": f["name"].split("/")[-1], "full_path": f["name"], "id": f["id"]} for f in floors[:10]]
    }

    return str(result)

@mcp.tool()
async def get_ap_inventory(limit: int = 500, offset: int = 1) -> str:
    """
    Get wireless Access Point inventory with health information.

    Args:
        limit: Number of APs to retrieve (max 500 per page, default 500).
        offset: Starting offset for pagination (default 1, use 1-based indexing).

    Returns AP details including hostname, model, IP address, and management info.
    """
    params = {
        "family": "Unified AP",
        "offset": offset,
        "limit": min(limit, 500)  # API limit is 500
    }

    data = await dnac.get("/dna/intent/api/v1/network-device", params=params)

    if "response" not in data:
        return f"Error retrieving APs: {data.get('error', 'Unknown error')}"

    aps = data["response"]

    # Extract key information
    ap_list = []
    model_counts = {}

    for ap in aps:
        model = ap.get("type", "Unknown")
        model_counts[model] = model_counts.get(model, 0) + 1

        ap_list.append({
            "hostname": ap.get("hostname"),
            "model": model,
            "ip": ap.get("managementIpAddress"),
            "mac": ap.get("macAddress"),
            "serial": ap.get("serialNumber"),
            "software_version": ap.get("softwareVersion"),
            "location": ap.get("location")
        })

    result = {
        "retrieved_count": len(aps),
        "offset": offset,
        "limit": limit,
        "access_points": ap_list[:50],  # Limit display to first 50
        "model_distribution": dict(sorted(model_counts.items(), key=lambda x: x[1], reverse=True)),
        "note": "Use offset parameter to retrieve more APs (API limit: 500 per request)"
    }

    return str(result)

@mcp.tool()
async def get_wireless_issues(priority: str = "p1", status: str = "ACTIVE") -> str:
    """
    Get active wireless network issues with root cause analysis.

    Args:
        priority: Issue priority (p1, p2, p3, p4 - default: p1 for critical).
        status: Issue status (ACTIVE, RESOLVED - default: ACTIVE).

    Returns issues with suggested remediation actions.
    """
    params = {
        "priority": priority.lower(),
        "issueStatus": status.upper()
    }

    data = await dnac.get("/dna/intent/api/v1/issues", params=params)

    if "response" not in data:
        return f"Error retrieving issues: {data.get('error', 'Unknown error')}"

    issues = data["response"]

    issue_list = []
    for issue in issues:
        suggested_actions = issue.get("suggestedActions", [])
        first_action = suggested_actions[0].get("message", "No action suggested") if suggested_actions else "No action suggested"

        issue_list.append({
            "issue_id": issue.get("issueId"),
            "name": issue.get("name"),
            "priority": issue.get("priority"),
            "status": issue.get("status"),
            "category": issue.get("category"),
            "device_type": issue.get("deviceType"),
            "suggested_fix": first_action,
            "occurrence_count": issue.get("occurrenceCount", 1)
        })

    result = {
        "total_issues": len(issues),
        "priority_filter": priority,
        "status_filter": status,
        "issues": issue_list
    }

    return str(result)

@mcp.tool()
async def get_unhealthy_clients(health_threshold: int = 7) -> str:
    """
    Get wireless client health statistics and identify unhealthy clients.

    Args:
        health_threshold: Health score threshold (0-100). Clients below this are unhealthy (default: 7).

    Returns aggregated health statistics showing counts of healthy vs unhealthy clients.
    """
    params = {"timestamp": ""}  # Empty timestamp = current time

    data = await dnac.get("/dna/intent/api/v1/client-health", params=params)

    if "response" not in data:
        return f"Error retrieving client health: {data.get('error', 'Unknown error')}"

    response = data["response"]

    total_clients = 0
    unhealthy_count = 0
    health_categories = []

    for entry in response:
        score_details = entry.get("scoreDetail", [])

        for detail in score_details:
            # Extract category and score
            category = detail.get("scoreCategory", {})
            score_value = detail.get("scoreValue", {})

            # Handle both dict and direct value formats
            cat_name = category.get("value", str(category)) if isinstance(category, dict) else str(category)
            score = score_value.get("value") if isinstance(score_value, dict) else score_value
            client_count = detail.get("clientCount", 0)

            health_categories.append({
                "category": cat_name,
                "score": score,
                "client_count": client_count
            })

            total_clients += client_count

            # Count unhealthy clients (score < threshold)
            if score is not None and isinstance(score, (int, float)) and score < health_threshold:
                unhealthy_count += client_count

    result = {
        "total_clients": total_clients,
        "unhealthy_clients": unhealthy_count,
        "health_threshold": health_threshold,
        "percentage_unhealthy": round((unhealthy_count / total_clients * 100), 2) if total_clients > 0 else 0,
        "health_categories": health_categories,
        "status": "All clients healthy" if unhealthy_count == 0 else f"{unhealthy_count} clients need attention"
    }

    return str(result)

@mcp.tool()
async def get_client_detail(mac_address: str) -> str:
    """
    Get detailed health and connection information for a specific wireless client.

    Args:
        mac_address: MAC address of the client (format: xx:xx:xx:xx:xx:xx or xx-xx-xx-xx-xx-xx).

    Returns comprehensive client details including health score, onboarding status, connection quality.
    """
    params = {
        "macAddress": mac_address,
        "timestamp": ""  # Current time
    }

    data = await dnac.get("/dna/intent/api/v1/client-detail", params=params)

    if "detail" not in data:
        return f"Error: Client not found or error retrieving details: {data.get('error', 'Unknown error')}"

    detail = data["detail"]

    # Extract key information
    health_score = detail.get("healthScore", [{}])[0].get("score", "N/A")
    onboarding = detail.get("onboarding", {})
    connection_info = detail.get("connectionInfo", {})

    result = {
        "mac_address": mac_address,
        "health_score": health_score,
        "ip_address": detail.get("ipAddress"),
        "hostname": detail.get("hostName"),
        "user_id": detail.get("userId"),
        "ssid": detail.get("ssid"),
        "frequency": detail.get("frequency"),
        "channel": detail.get("channel"),
        "onboarding_status": onboarding.get("status"),
        "onboarding_time": onboarding.get("onboardingTime"),
        "connected_device": detail.get("connectedDevice", [{}])[0].get("name"),
        "connection_status": connection_info.get("connectionStatus"),
        "rssi": connection_info.get("rssi"),
        "snr": connection_info.get("snr"),
        "site_hierarchy": detail.get("siteHierarchy"),
        "vlan": detail.get("vlanId")
    }

    return str(result)

@mcp.tool()
async def get_app_health(site_id: Optional[str] = None) -> str:
    """
    Get application health statistics and performance metrics.

    Args:
        site_id: Optional site ID to filter applications by location.

    Returns application health scores and performance data.
    """
    params = {}
    if site_id:
        params["siteId"] = site_id

    data = await dnac.get("/dna/intent/api/v1/application-health", params=params)

    if "response" not in data:
        return f"Error retrieving application health: {data.get('error', 'Unknown error')}"

    apps = data["response"]

    app_list = []
    for app in apps[:50]:  # Limit to first 50 apps
        app_list.append({
            "name": app.get("name"),
            "health_score": app.get("healthScore"),
            "business_relevance": app.get("businessRelevance"),
            "traffic_class": app.get("trafficClass"),
            "usage": app.get("usage")
        })

    result = {
        "total_applications": len(apps),
        "applications": app_list,
        "site_filter": site_id if site_id else "All sites"
    }

    return str(result)

@mcp.tool()
async def get_compliance_status(device_uuid: Optional[str] = None, compliance_type: str = "NON_COMPLIANT") -> str:
    """
    Check device compliance status (configuration drift, image compliance).

    Args:
        device_uuid: Optional device UUID to check specific device.
        compliance_type: Filter by compliance status (NON_COMPLIANT, COMPLIANT - default: NON_COMPLIANT).

    Returns compliance details including configuration and image status.
    """
    params = {"complianceStatus": compliance_type}
    if device_uuid:
        params["deviceUuid"] = device_uuid

    data = await dnac.get("/dna/intent/api/v1/compliance/detail", params=params)

    if "response" not in data:
        return f"Error retrieving compliance status: {data.get('error', 'Unknown error')}"

    compliance_data = data["response"]

    compliance_list = []
    for item in compliance_data[:50]:  # Limit to first 50
        compliance_list.append({
            "device_uuid": item.get("deviceUuid"),
            "hostname": item.get("hostName"),
            "compliance_status": item.get("complianceStatus"),
            "compliance_type": item.get("complianceType"),
            "last_update_time": item.get("lastUpdateTime"),
            "mismatch_details": item.get("mismatchDetails", "N/A")
        })

    result = {
        "total_devices": len(compliance_data),
        "compliance_filter": compliance_type,
        "devices": compliance_list
    }

    return str(result)

def main():
    """Main entry point for the MCP server."""
    mcp.run(transport='stdio')

if __name__ == "__main__":
    main()
