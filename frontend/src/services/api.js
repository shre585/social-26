const BASE_URL = (import.meta.env.VITE_API_URL || '').replace(/\/+$/, '');

export function resolveApiUrl(path) {
  if (!path) return path;
  if (/^(https?:|blob:|data:)/i.test(path)) return path;
  return `${BASE_URL}${path.startsWith('/') ? '' : '/'}${path}`;
}

async function handleResponse(response) {
  if (!response.ok) {
    let errorDetail = 'Request failed';
    try {
      const data = await response.json();
      errorDetail = data.detail || data.message || JSON.stringify(data);
    } catch (e) {
      errorDetail = response.statusText || `HTTP ${response.status}`;
    }
    throw new Error(errorDetail);
  }
  return response.json();
}

function handleNetworkError(err) {
  if (err.message && err.message.includes('Failed to fetch')) {
    throw new Error("Can't reach the server. Is the backend running?");
  }
  throw err;
}

export const api = {
  async getHealth() {
    try {
      const res = await fetch(`${BASE_URL}/api/health`);
      return await handleResponse(res);
    } catch (err) {
      handleNetworkError(err);
    }
  },

  async getPlatforms() {
    try {
      const res = await fetch(`${BASE_URL}/api/platforms`);
      return await handleResponse(res);
    } catch (err) {
      handleNetworkError(err);
    }
  },

  async uploadFile(file, onProgress) {
    // Wake sleeping backend before opening a large multipart upload stream
    try {
      await fetch(`${BASE_URL}/api/health`, { method: 'GET' });
    } catch (e) {
      // Proceed to XHR which handles connection diagnostics
    }

    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      const formData = new FormData();
      formData.append('file', file);

      xhr.open('POST', `${BASE_URL}/api/upload`);
      xhr.timeout = 180000;

      if (xhr.upload && onProgress) {
        xhr.upload.onprogress = (event) => {
          if (event.lengthComputable) {
            const percent = Math.round((event.loaded / event.total) * 100);
            onProgress(percent);
          }
        };
      }

      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300) {
          try {
            resolve(JSON.parse(xhr.responseText));
          } catch (e) {
            reject(new Error('Invalid response from server'));
          }
        } else {
          try {
            const errData = JSON.parse(xhr.responseText);
            reject(new Error(errData.detail || `Upload failed with status ${xhr.status}`));
          } catch (e) {
            reject(new Error(`Upload failed with status ${xhr.status}`));
          }
        }
      };

      xhr.ontimeout = () => {
        reject(new Error('Upload timed out. Please try a smaller file or check your connection.'));
      };

      xhr.onerror = () => {
        reject(new Error("Upload connection was reset or the server is unreachable. Please ensure the file is under 100 MB on free hosting and retry."));
      };

      xhr.send(formData);
    });
  },

  async uploadUrl(url) {
    try {
      const res = await fetch(`${BASE_URL}/api/upload-url`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url })
      });
      return await handleResponse(res);
    } catch (err) {
      handleNetworkError(err);
    }
  },

  async startProcessing(payload) {
    try {
      const res = await fetch(`${BASE_URL}/api/process`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      return await handleResponse(res);
    } catch (err) {
      handleNetworkError(err);
    }
  },

  async getStatus(jobId) {
    try {
      const res = await fetch(`${BASE_URL}/api/status/${jobId}`);
      return await handleResponse(res);
    } catch (err) {
      handleNetworkError(err);
    }
  },

  async getResults(jobId) {
    try {
      const res = await fetch(`${BASE_URL}/api/results/${jobId}`);
      return await handleResponse(res);
    } catch (err) {
      handleNetworkError(err);
    }
  },

  async getJobs() {
    try {
      const res = await fetch(`${BASE_URL}/api/jobs`);
      return await handleResponse(res);
    } catch (err) {
      handleNetworkError(err);
    }
  },

  async deleteJob(jobId) {
    try {
      const res = await fetch(`${BASE_URL}/api/results/${jobId}`, {
        method: 'DELETE'
      });
      return await handleResponse(res);
    } catch (err) {
      handleNetworkError(err);
    }
  },

  async updateClipContent(jobId, clipId, platformId, data) {
    try {
      const res = await fetch(`${BASE_URL}/api/results/${jobId}/clips/${clipId}/${platformId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
      });
      return await handleResponse(res);
    } catch (err) {
      handleNetworkError(err);
    }
  },

  getDownloadAllUrl(jobId) {
    return `${BASE_URL}/api/download-all/${jobId}`;
  },

  async getSettings() {
    try {
      const res = await fetch(`${BASE_URL}/api/settings`);
      return await handleResponse(res);
    } catch (err) {
      handleNetworkError(err);
    }
  },

  async saveApiKey(provider, apiKey) {
    try {
      const res = await fetch(`${BASE_URL}/api/settings/keys`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ provider, api_key: apiKey })
      });
      return await handleResponse(res);
    } catch (err) {
      handleNetworkError(err);
    }
  },

  async deleteApiKey(provider) {
    try {
      const res = await fetch(`${BASE_URL}/api/settings/keys/${provider}`, {
        method: 'DELETE'
      });
      return await handleResponse(res);
    } catch (err) {
      handleNetworkError(err);
    }
  },

  async getAIStatus(verify = true) {
    try {
      const res = await fetch(`${BASE_URL}/api/ai/status?verify=${verify ? 'true' : 'false'}`);
      return await handleResponse(res);
    } catch (err) {
      handleNetworkError(err);
    }
  },

  async previewSpeed(payload) {
    try {
      const res = await fetch(`${BASE_URL}/api/speed/preview`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      return await handleResponse(res);
    } catch (err) {
      handleNetworkError(err);
    }
  },

  async applySpeed(payload) {
    try {
      const res = await fetch(`${BASE_URL}/api/speed/apply`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      return await handleResponse(res);
    } catch (err) {
      handleNetworkError(err);
    }
  },

  async regenerateClips(payload) {
    try {
      const res = await fetch(`${BASE_URL}/api/clips/regenerate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      return await handleResponse(res);
    } catch (err) {
      handleNetworkError(err);
    }
  },

  async retryAnalysis(payload) {
    try {
      const res = await fetch(`${BASE_URL}/api/analyze/retry`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      return await handleResponse(res);
    } catch (err) {
      handleNetworkError(err);
    }
  }
};
