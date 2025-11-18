import os
import requests
import json
import urllib3
from dotenv import load_dotenv

# Disable SSL warnings (standard for internal DNAC labs with self-signed certs)
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Load environment variables
load_dotenv()

DNAC_URL = os.getenv("DNAC_URL")
DNAC_USER = os.getenv("DNAC_USER")
DNAC_PASSWORD = os.getenv("DNAC_PASSWORD")

# Global Headers (will be updated with Token)
HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json"
}

def print_json(data):
    """Helper to print readable JSON"""
    print(json.dumps(data, indent=2))

def get_auth_token():
    """Authenticates and returns the X-Auth-Token"""
    url = f"{DNAC_URL}/dna/system/api/v1/auth/token"
    try:
        response = requests.post(url, auth=(DNAC_USER, DNAC_PASSWORD), verify=False)
        response.raise_for_status()
        token = response.json()["Token"]
        print(f"✅ [Authentication] Success! Token received.")
        return token
    except Exception as e:
        print(f"❌ [Authentication] Failed: {e}")
        exit()

# ---------------------------------------------------------
# 1. CLIENT 360 & ONBOARDING
# ---------------------------------------------------------
def get_client_detail(mac_address):
    """Get detailed health and connection info for a specific client"""
    print(f"\n--- 1. Testing Client Detail ({mac_address}) ---")
    url = f"{DNAC_URL}/dna/intent/api/v1/client-detail"
    params = {"macAddress": mac_address, "timestamp": ""} # Empty timestamp = current
    
    response = requests.get(url, headers=HEADERS, params=params, verify=False)
    if response.status_code == 200:
        data = response.json()
        # Print only key info to avoid spamming console
        if "detail" in data and "onboarding" in data["detail"]:
            onboarding = data["detail"]["onboarding"]
            print(f"Client Health Score: {data['detail']['healthScore'][0]['score']}")
            print(f"Onboarding Status: {onboarding.get('status')}")
        else:
            print_json(data)
    else:
        print(f"Failed: {response.text}")

# ---------------------------------------------------------
# 2. WIRELESS ISSUES (ROOT CAUSE)
# ---------------------------------------------------------
def get_wireless_issues():
    """Get active P1/P2 wireless issues"""
    print(f"\n--- 2. Testing Wireless Issues ---")
    url = f"{DNAC_URL}/dna/intent/api/v1/issues"
    params = {
        "priority": "p1",
        "issueStatus": "ACTIVE"
    }
    
    response = requests.get(url, headers=HEADERS, params=params, verify=False)
    if response.status_code == 200:
        issues = response.json().get("response", [])
        print(f"Found {len(issues)} Active High-Priority Issues.")
        for issue in issues[:3]: # Print first 3 only
            print(f"- {issue['issueId']}: {issue['name']}")
            print(f"  Suggested Fix: {issue.get('suggestedActions', [{'message': 'None'}])[0]['message']}")
    else:
        print(f"Failed: {response.text}")

# ---------------------------------------------------------
# 3. ROGUE ACCESS POINTS
# ---------------------------------------------------------
def get_rogue_threats():
    """Get a list of Rogue APs detected"""
    print(f"\n--- 3. Testing Rogue Threats ---")
    # Note: Rogue AP endpoint varies by DNAC version. Try multiple possible paths.
    endpoints = [
        f"{DNAC_URL}/dna/intent/api/v1/security/rogue/access-point",
        f"{DNAC_URL}/api/v1/security/rogue-ap",
        f"{DNAC_URL}/dna/intent/api/v1/wireless/rogue-ap"
    ]

    for url in endpoints:
        response = requests.get(url, headers=HEADERS, verify=False)
        if response.status_code == 200:
            rogues = response.json().get("response", [])
            print(f"Found {len(rogues)} Rogue APs.")
            for rogue in rogues[:3]:
                print(f"- MAC: {rogue.get('macAddress', 'N/A')} | SSID: {rogue.get('ssid', 'N/A')} | Type: {rogue.get('threatType', 'N/A')}")
            return

    # If none of the endpoints worked
    print(f"Failed: Rogue AP endpoint not available in this DNAC version or requires different permissions.")

# ---------------------------------------------------------
# 4. AP HEALTH & INTERFERENCE (DEVICE DETAIL)
# ---------------------------------------------------------
def get_ap_inventory():
    """Get all Wireless APs and their health using pagination"""
    print(f"\n--- 4. Testing AP Inventory & Health ---")
    url = f"{DNAC_URL}/dna/intent/api/v1/network-device"

    all_aps = []
    offset = 1
    limit = 500  # Max per request

    print("Fetching APs with pagination...")
    while True:
        params = {
            "family": "Unified AP",
            "offset": offset,
            "limit": limit
        }

        response = requests.get(url, headers=HEADERS, params=params, verify=False)
        if response.status_code == 200:
            aps = response.json().get("response", [])
            all_aps.extend(aps)

            print(f"  Retrieved {len(aps)} APs (offset {offset})")

            # If we got fewer than the limit, we've reached the end
            if len(aps) < limit:
                break

            # Move to next page
            offset += limit
        else:
            print(f"Failed on offset {offset}: {response.text}")
            break

    print(f"\n✅ Total Access Points Found: {len(all_aps)}")

    if all_aps:
        print(f"\nSample APs (first 5):")
        for ap in all_aps[:5]:
            print(f"  - {ap['hostname']} ({ap['type']}) | IP: {ap['managementIpAddress']}")

        # Show AP breakdown by model if desired
        models = {}
        for ap in all_aps:
            model = ap.get('type', 'Unknown')
            models[model] = models.get(model, 0) + 1

        print(f"\n📊 AP Models Distribution:")
        for model, count in sorted(models.items(), key=lambda x: x[1], reverse=True)[:5]:
            print(f"  - {model}: {count} APs")

        # Return first AP ID for further testing
        return all_aps[0]['id']
    else:
        print("No APs found.")
        return None

# ---------------------------------------------------------
# 5. UNHEALTHY WIRELESS CLIENTS
# ---------------------------------------------------------
def get_unhealthy_clients(health_threshold=7, max_clients=100):
    """Get wireless clients with poor health scores"""
    print(f"\n--- 5. Testing Unhealthy Client Detection ---")
    print(f"Looking for clients with health score < {health_threshold}")

    # Use assurance/health endpoint for client health statistics
    url = f"{DNAC_URL}/dna/data/api/v1/assurance/health"

    # Try to get wireless client health
    params = {
        "category": "wireless_client",
        "healthCategory": "POOR,FAIR"  # Get poor and fair health clients
    }

    print("\nAttempting to fetch unhealthy wireless client data...")
    response = requests.get(url, headers=HEADERS, params=params, verify=False)

    if response.status_code == 200:
        data = response.json()
        print(f"\n✅ Response received successfully")
        print_json(data)

        # Try to extract client counts
        response_data = data.get("response", [])
        total_unhealthy = len(response_data) if isinstance(response_data, list) else 0

        print(f"\n{'='*60}")
        print(f"✅ Found {total_unhealthy} unhealthy clients")
        print(f"{'='*60}")

        return {"unhealthy": total_unhealthy, "data": response_data}
    else:
        # Try alternative endpoint - client count endpoint
        print(f"Assurance endpoint not available, trying client count endpoint...")

        url = f"{DNAC_URL}/dna/intent/api/v1/client-health"
        params = {"timestamp": ""}

        response = requests.get(url, headers=HEADERS, params=params, verify=False)
        if response.status_code == 200:
            data = response.json().get("response", [])

            # Parse client health scores
            print(f"\n📊 Client Health Summary:")
            total_clients = 0
            unhealthy_count = 0

            for entry in data:
                # Each entry contains scoreDetail with health buckets
                score_details = entry.get("scoreDetail", [])

                for detail in score_details:
                    # Get score category and value
                    category = detail.get("scoreCategory", {})
                    score_value = detail.get("scoreValue", {})

                    # Extract values safely
                    if isinstance(category, dict):
                        cat_value = category.get("value", "")
                    else:
                        cat_value = str(category)

                    if isinstance(score_value, dict):
                        score = score_value.get("value")
                    else:
                        score = score_value

                    client_count = detail.get("clientCount", 0)

                    print(f"Category: {cat_value}, Score: {score}, Clients: {client_count}")

                    total_clients += client_count

                    # Count unhealthy (score < 7)
                    if score is not None and isinstance(score, (int, float)) and score < health_threshold:
                        unhealthy_count += client_count

            print(f"\n{'='*60}")
            print(f"✅ Found {unhealthy_count} unhealthy clients out of {total_clients} total")
            print(f"{'='*60}")

            if unhealthy_count > 0 and total_clients > 0:
                print(f"\n🔴 Unhealthy Client Summary:")
                print(f"   Health < {health_threshold} threshold: {unhealthy_count} clients")
                print(f"   Percentage: {(unhealthy_count/total_clients*100):.1f}%")
            else:
                print("\n✅ All wireless clients are healthy!")

            return {"total": total_clients, "unhealthy": unhealthy_count}
        else:
            print(f"Failed: {response.text}")
            return None

# ---------------------------------------------------------
# 6. APPLICATION HEALTH
# ---------------------------------------------------------
def get_app_health(site_id=None):
    """Get Application Health stats"""
    print(f"\n--- 6. Testing Application Health ---")
    url = f"{DNAC_URL}/dna/intent/api/v1/application-health"
    params = {}
    if site_id:
        params['siteId'] = site_id

    response = requests.get(url, headers=HEADERS, params=params, verify=False)
    if response.status_code == 200:
        apps = response.json().get("response", [])
        print(f"Found {len(apps)} Applications monitored.")
        for app in apps[:3]:
            print(f"- {app['name']}: Health {app['healthScore']}")
    else:
        print(f"Failed: {response.text}")

# ---------------------------------------------------------
# 9. COMPLIANCE (WLC/AP Config Drift)
# ---------------------------------------------------------
def get_compliance_status(device_uuid=None):
    """Check if a device is compliant with Golden Image/Config"""
    print(f"\n--- 9. Testing Compliance Status ---")
    url = f"{DNAC_URL}/dna/intent/api/v1/compliance/detail"
    params = {"complianceStatus": "NON_COMPLIANT"}
    if device_uuid:
        params['deviceUuid'] = device_uuid
    
    response = requests.get(url, headers=HEADERS, params=params, verify=False)
    if response.status_code == 200:
        data = response.json().get("response", [])
        print(f"Found {len(data)} Non-Compliant devices (filtered).")
        if data:
            print(f"Reason for first device: {data[0].get('mismatchDetails', 'N/A')}")
    else:
        print(f"Failed: {response.text}")

# ---------------------------------------------------------
# 10. SITE HIERARCHY (Required for Filters)
# ---------------------------------------------------------
def get_site_hierarchy():
    """Get Site IDs to use in other filters"""
    print(f"\n--- 10. Testing Site Hierarchy ---")
    url = f"{DNAC_URL}/dna/intent/api/v1/site"

    response = requests.get(url, headers=HEADERS, verify=False)
    if response.status_code == 200:
        sites = response.json().get("response", [])
        print(f"Found {len(sites)} configured sites\n")

        # Categorize by hierarchy depth (slash count)
        root_sites = []  # Global/Area (depth 0-1)
        buildings = []   # Buildings (depth 2)
        floors = []      # Floors (depth 3+)

        for site in sites:
            site_name = site.get("siteNameHierarchy", site.get("name", "Unknown"))
            site_id = site.get("id", "N/A")
            depth = site_name.count("/")

            if depth <= 1:
                root_sites.append((site_name, site_id))
            elif depth == 2:
                buildings.append((site_name, site_id))
            else:
                floors.append((site_name, site_id))

        # Print organized output
        if root_sites:
            print(f"🌍 Root/Area Sites: {len(root_sites)}")
            for name, site_id in root_sites:
                print(f"  {name}")

        if buildings:
            print(f"\n🏢 Buildings: {len(buildings)}")
            # Extract just building names from paths
            building_names = sorted(set([name.split("/")[-1] for name, _ in buildings]))
            for building in building_names[:10]:  # Show first 10
                print(f"  - {building}")
            if len(building_names) > 10:
                print(f"  ... and {len(building_names) - 10} more")

        if floors:
            print(f"\n🏗️  Floors/Spaces: {len(floors)}")
            print(f"  (Showing sample from first building)")
            # Show floors from first building only
            if buildings:
                first_building = buildings[0][0]
                building_floors = [name for name, _ in floors if name.startswith(first_building)]
                for floor_name in building_floors[:5]:
                    floor = floor_name.split("/")[-1]
                    print(f"  - {floor}")

        # Export site list to JSON for reference
        site_data = [{"name": name, "id": site_id, "depth": name.count("/")}
                     for name, site_id in root_sites + buildings + floors]

        print(f"\n💾 Site data available: {len(site_data)} sites with IDs")

        # Return first building site ID for other tests (more useful than root)
        if buildings:
            return buildings[0][1]
        elif sites:
            return sites[0]['id']
        return None
    else:
        print(f"Failed: {response.text}")
        return None

# ---------------------------------------------------------
# MAIN EXECUTION FLOW
# ---------------------------------------------------------
if __name__ == "__main__":
    # 1. Authenticate
    token = get_auth_token()
    HEADERS["X-Auth-Token"] = token

    # 2. Get Site ID (needed for some filters)
    site_id = get_site_hierarchy()

    # 3. Get AP Info (needed for Compliance/Health checks)
    ap_id = get_ap_inventory()

    # 4. Run specific tests
    get_wireless_issues()
    get_rogue_threats()

    # 5. Check for unhealthy clients
    get_unhealthy_clients(health_threshold=7, max_clients=50)

    if site_id:
        get_app_health(site_id=site_id)
    
    if ap_id:
        get_compliance_status(device_uuid=ap_id)

    # 5. Test Client Detail (Replace with a REAL MAC from your network to work)
    # Warning: Random MACs will return "Client not found"
    test_mac = "00:11:22:33:44:55" 
    # get_client_detail(test_mac) 
    print(f"\nNote: Uncomment 'get_client_detail' in the script and add a real MAC to test client 360.")
