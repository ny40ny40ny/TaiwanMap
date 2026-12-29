// Picks the storage backend: Firebase when firebase-config.js is filled in, else this browser
import { firebaseConfig } from "./firebase-config.js";

const GROUPS_KEY = "taiwanmap_local_groups_v1";
const GROUP_COLORS = ["#c0392b", "#d35400", "#27ae60", "#2980b9", "#8e44ad", "#16a085", "#c2185b", "#5d6d7e"];

function createLocalClient() {
  const user = { uid: "local", displayName: "", email: "", photoURL: "" };
  const groupsListeners = new Set();
  let groups = readGroups();

  function readGroups() {
    try {
      const list = JSON.parse(localStorage.getItem(GROUPS_KEY) || "[]");
      return Array.isArray(list) ? list.filter((g) => g && g.id) : [];
    } catch (_) {
      return [];
    }
  }

  function emitGroups() {
    groupsListeners.forEach((fn) => {
      try {
        fn(groups);
      } catch (err) {
        console.error(err);
      }
    });
  }

  function commit(next) {
    localStorage.setItem(GROUPS_KEY, JSON.stringify(next));
    groups = next;
    emitGroups();
  }

  // Another tab changed the groups
  window.addEventListener("storage", (e) => {
    if (e.key !== GROUPS_KEY) return;
    groups = readGroups();
    emitGroups();
  });

  const cleanIds = (ids) => Array.from(new Set((ids || []).map((s) => String(s).slice(0, 120)))).slice(0, 250);

  function cleanMeta({ name, note = "", color = GROUP_COLORS[0] }) {
    const trimmed = String(name || "").trim().slice(0, 50);
    if (!trimmed) throw new Error("EMPTY_NAME");
    return {
      name: trimmed,
      note: String(note || "").trim().slice(0, 200),
      color: /^#[0-9a-fA-F]{6}$/.test(String(color)) ? color : GROUP_COLORS[0],
    };
  }

  function patch(id, changes) {
    commit(groups.map((g) => (g.id === id ? { ...g, ...changes, updatedAtMs: Date.now() } : g)));
  }

  const unavailable = async () => {
    throw new Error("CLOUD_NOT_CONFIGURED");
  };

  return {
    isLocal: true,
    GROUP_COLORS,
    isReady: () => true,
    isInAppWebView: () => false,
    getUser: () => user,
    isAdmin: () => false,
    getGroups: () => groups,
    signInWithGoogle: unavailable,
    signOutUser: async () => {},
    syncUserProfileAndFavorites: async () => {},
    submitFeedback: unavailable,
    fetchApprovedCommunityByPref: async () => [],
    fetchMyCommunityAttractions: async () => [],
    submitCommunityAttraction: unavailable,
    deleteCommunityAttraction: unavailable,
    updateCommunityAttractionStatus: unavailable,
    fetchAdminDashboardData: unavailable,
    updateFeedbackStatus: unavailable,
    deleteFeedback: unavailable,
    async createGroup({ attractionIds = [], stationIds = [], ...meta }) {
      const now = Date.now();
      const id = `g${now.toString(36)}${Math.random().toString(36).slice(2, 7)}`;
      const group = {
        id,
        ...cleanMeta(meta),
        attractionIds: cleanIds(attractionIds),
        stationIds: cleanIds(stationIds),
        createdAtMs: now,
        updatedAtMs: now,
      };
      commit([group, ...groups]);
      return id;
    },
    updateGroup: async (id, meta) => patch(id, cleanMeta(meta)),
    setGroupAttractions: async (id, ids) => patch(id, { attractionIds: cleanIds(ids) }),
    setGroupStations: async (id, ids) => patch(id, { stationIds: cleanIds(ids) }),
    deleteGroup: async (id) => commit(groups.filter((g) => g.id !== id)),
    onAuthChange(cb) {
      cb(user);
      return () => {};
    },
    onGroupsChange(cb) {
      groupsListeners.add(cb);
      cb(groups);
      return () => groupsListeners.delete(cb);
    },
    onCloudFavoritesChange: () => () => {},
    onSyncStatusChange: () => () => {},
  };
}

if (firebaseConfig.apiKey) {
  await import("./firebase-cloud.js");
} else {
  window.FirebaseClient = createLocalClient();
  window.dispatchEvent(new CustomEvent("firebase-client-ready"));
}
