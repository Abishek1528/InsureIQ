import React, { useState } from 'react';
import './App.css';
import InsuranceForm from './components/InsuranceForm';
import ResultsDisplay from './components/ResultsDisplay';
import ChatInterface from './components/ChatInterface';
import AdminPanel from './components/AdminPanel';
import { getRecommendation } from './services/api';

function App() {
  const [loading, setLoading] = useState(false);
  const [results, setResults] = useState(null);
  const [error, setError] = useState(null);
  const [sessionId, setSessionId] = useState(null);
  const [userProfile, setUserProfile] = useState(null);
  const [showAdmin, setShowAdmin] = useState(false);

  const handleFormSubmit = async (formData) => {
    setLoading(true);
    setError(null);
    setResults(null);
    setSessionId(null);

    try {
      const data = await getRecommendation(formData);
      setResults(data);
      setUserProfile({
        full_name: formData.name,
        age: parseInt(formData.age, 10),
        lifestyle: formData.lifestyle,
        medical_history: formData.pre_existing_conditions || "None",
        income: formData.income_band,
        location: formData.city_tier
      });
      // The updated API returns both the data and the session_id
      setSessionId(data.session_id);
    } catch (err) {
      setError(err.message || 'Something went wrong while fetching recommendations.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="App">
      <header className="header">
        <div className="header-top">
          <h1>InsureIQ</h1>
          <button 
            className="admin-toggle-btn" 
            onClick={() => setShowAdmin(!showAdmin)}
          >
            {showAdmin ? 'View Recommendations' : 'Admin Panel'}
          </button>
        </div>
        <p>AI-Powered Personalized Insurance Recommendations</p>
      </header>

      <main>
        {showAdmin ? (
          <AdminPanel />
        ) : (
          <>
            <InsuranceForm onSubmit={handleFormSubmit} loading={loading} />

            {error && (
              <div className="error-banner">
                ⚠️ {error}
              </div>
            )}

            {results && <ResultsDisplay data={results} />}
          </>
        )}
      </main>

      {/* Floating Chat Assistant */}
      {sessionId && <ChatInterface sessionId={sessionId} userProfile={userProfile} />}
    </div>
  );
}

export default App;
