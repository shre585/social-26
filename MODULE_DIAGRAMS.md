# System Architecture & Module Flowcharts — social-26

This document contains comprehensive Mermaid diagrams for every requested module of the **social-26** platform.

---

## 1. User Interface and Dashboard Module Diagram

```mermaid
flowchart TD
    User([User / Creator]) --> UI["Web UI (React 18 + Vite)"]
    
    subgraph UI_Layer ["User Interface & Navigation"]
        UI --> Nav["Navigation Bar"]
        Nav --> TabCreate["Create Mode (/)]"]
        Nav --> TabDash["Dashboard Mode (/dashboard)]"]
        Nav --> ThemeToggle["Theme Switcher (Dark / Light)"]
    end

    subgraph Create_View ["Create & Configuration View"]
        TabCreate --> DualPurpose["Dual Purpose Switcher (General 🌐 vs Educational 🎓)"]
        TabCreate --> UpZone["Media Dropzone (Video / Audio / PDF / Text)"]
        TabCreate --> CtrlPanel["Pipeline Controls"]
        
        CtrlPanel --> Sliders["Max Clips (1-5) & Length Slider (15s-90s)"]
        CtrlPanel --> ReframeStyle["Reframe Style (Blurred 9:16 / Centered / Original)"]
        CtrlPanel --> ToneSelect["Tone Selector (Educational, Storytelling, Viral, etc.)"]
        CtrlPanel --> PlatformToggles["Target Platforms (IG, YT, X, LinkedIn, Carousel)"]
    end

    subgraph Live_Pipeline ["Live Pipeline Feedback"]
        UpZone --> Trigger["Process Button Click"]
        Trigger --> Polling["Real-time Progress Tracker (SSE / Polling)"]
        Polling --> StepBar["Stepped Visualizer (Extract → Transcribe → LLM → FFmpeg)"]
    end

    subgraph Dashboard_View ["Dashboard & History View"]
        TabDash --> JobHistory["Historical Processing Jobs List"]
        JobHistory --> JobCard["Job Summary Card"]
        JobCard --> ActionReopen["Inspect Results"]
        JobCard --> ActionDownload["One-Click Zip Download"]
        JobCard --> ActionDelete["Prune Cache"]
    end

    subgraph Results_Presentation ["Interactive Output Center"]
        Polling --> ResView["Results Display Page"]
        ResView --> ClipGrid["Platform-Ready Highlight Clips Grid"]
        ResView --> ExtrasTab["Interactive Extras (Quiz / Hooks / Newsletter)"]
        ResView --> RawTranscript["Timestamped Transcript Viewer"]
    end
```

---

## 2. Media Input and Preprocessing Module Diagram
> **Flowchart:** File Upload / YouTube URL → File Validation → Format Detection → Audio/Text Extraction → Preprocessed Content

```mermaid
flowchart TD
    RawInput(["File Upload / YouTube URL"]) --> Validate["File Validation"]
    
    subgraph Preprocessing_Stage ["Media Preprocessing Engine"]
        Validate --> FormatDetect["Format Detection"]
        
        FormatDetect -->|"Video (MP4, MOV, MKV, WebM)"| VideoBranch["Video Stream Pipeline"]
        FormatDetect -->|"Audio (MP3, WAV, M4A, AAC)"| AudioBranch["Audio Stream Pipeline"]
        FormatDetect -->|"Document (PDF)"| DocBranch["Document Parsing Pipeline"]
        FormatDetect -->|"Plain Text (TXT, MD, SRT)"| TextBranch["Raw Text Pipeline"]
        
        VideoBranch --> ExtractAudio["Audio Extraction (FFmpeg: 16kHz Mono WAV)"]
        AudioBranch --> ResampleAudio["Audio Resampling & Normalization"]
        DocBranch --> ExtractPDFText["Text Extraction (PyPDF / pdfplumber)"]
        TextBranch --> CleanText["UTF-8 Sanitation & Text Extraction"]
    end
    
    ExtractAudio --> PreprocessedContent[("Preprocessed Content\n(Normalized Audio & Text Stream)")]
    ResampleAudio --> PreprocessedContent
    ExtractPDFText --> PreprocessedContent
    CleanText --> PreprocessedContent
```

---

## 3. Speech Recognition and Transcription Module Diagram
> **Flowchart:** Audio → Speech Recognition Model → Text Transcription → Timestamped Transcript

```mermaid
flowchart TD
    AudioStream[("Audio (16kHz WAV Stream)")] --> VAD["Voice Activity Detection (Silero VAD)"]
    
    subgraph ASR_Subsystem ["Speech Recognition & Alignment"]
        VAD --> ASRModel["Speech Recognition Model\n(Faster-Whisper / OpenAI Whisper)"]
        ASRModel --> Decoder["Sequence-to-Sequence Acoustic Decoding"]
        Decoder --> RawText["Text Transcription"]
        RawText --> WordTimestamps["Word-Level & Segment Timestamp Alignment"]
    end
    
    WordTimestamps --> OutputTranscript[("Timestamped Transcript\n[start_sec, end_sec, text, confidence]")]
```

---

## 4. Topic Identification and Keyword Detection Module Diagram
> **Flowchart:** Timestamped Transcript → Text Cleaning → NLP Processing → Topic Identification → Keyword Extraction → Topic and Timestamp Mapping

```mermaid
flowchart TD
    TranscriptIn[("Timestamped Transcript")] --> Clean["Text Cleaning\n(Remove noise, filler words, normalize punctuation)"]
    
    subgraph NLP_Detection ["NLP & Semantic Analysis"]
        Clean --> NLP["NLP Processing\n(Tokenization & Lemmatization)"]
        
        NLP --> ModeCheck{"AI Frontier or Heuristic"}
        ModeCheck -->|"Gemini 3.5 Flash"| LLMTopic["Semantic Topic Identification\n(Educational Concepts or Viral Retention Hooks)"]
        ModeCheck -->|"Heuristic Fallback"| TFIDFTopic["TF-IDF & Density Peak Scorer"]
        
        LLMTopic --> KeywordExt["Keyword Extraction\n(Technical tags & primary subject topics)"]
        TFIDFTopic --> KeywordExt
    end
    
    KeywordExt --> Mapping["Topic and Timestamp Mapping\n(Align extracted topics to exact audio timecodes)"]
    TranscriptIn --> Mapping
    Mapping --> MappedOutput[("Topic and Timestamp Data\n[topic, keywords, start_time, end_time, score]")]
```

---

## 5. Automatic Video Clip Extraction Module Diagram
> **Flowchart:** Topic and Timestamp Data → Start/End Time Selection → FFmpeg Processing → Clip Generation → Video Preview

```mermaid
flowchart TD
    TopicData[("Topic and Timestamp Data")] --> TimeSelect["Start/End Time Selection\n(Applies length constraints: 15s-60s & sentence boundary snapping)"]
    SourceVideo[("Original Video Source")] --> FFmpegExec
    
    subgraph FFmpeg_Pipeline ["Video Rendering Engine"]
        TimeSelect --> FFmpegExec["FFmpeg Processing"]
        
        FFmpegExec -->|"Blurred 9:16"| BlurFilter["Background Gaussian Blur + Centered Foreground"]
        FFmpegExec -->|"9:16 Center Crop"| CropFilter["Direct 9:16 Center Crop"]
        FFmpegExec -->|"Original 16:9"| DirectCut["High-Speed Stream Cut"]
        
        BlurFilter --> AudioMux["Audio Re-encode (AAC) & Faststart Injection"]
        CropFilter --> AudioMux
        DirectCut --> AudioMux
    end
    
    AudioMux --> ClipGen["Clip Generation (.mp4)"]
    ClipGen --> WebStream["HTTP Static Endpoint (/outputs/...)"]
    WebStream --> Preview["Video Preview Player\n(Interactive HTML5 / React Video Viewer)"]
```

---

## 6. Social Media Platform Customization and Content Generation Module Diagram
> **Flowchart:** Extracted Clips → Platform Selection → Aspect Ratio Selection → Tone Selection → Caption Language Selection → Caption and Hashtag Generation → Platform-Specific Output

```mermaid
flowchart TD
    ClipsIn[("Extracted Clips")] --> Config["Platform Customization Controller"]
    
    subgraph Configuration_Options ["User Selections"]
        Config --> PSelect["Platform Selection\n(Instagram, YouTube Shorts, X, LinkedIn, Carousel)"]
        Config --> AspectSelect["Aspect Ratio Selection\n(9:16 Vertical, 1:1 Square, 16:9 Landscape)"]
        Config --> ToneSelect["Tone Selection\n(Educational 🎓, Viral ⚡, Professional 💼, Storytelling 📖)"]
        Config --> LangSelect["Caption Language Selection\n(English, Hinglish, Spanish, etc.)"]
    end
    
    subgraph Generation_Pipeline ["Caption & Hashtag Engine"]
        PSelect & AspectSelect & ToneSelect & LangSelect --> PromptOrRule["Content Formatter Engine\n(Gemini 3.5 Flash or Structured Templates)"]
        ClipsIn --> PromptOrRule
        
        PromptOrRule --> CapGen["Caption and Hashtag Generation"]
        CapGen --> PlatformDispatch{"Target Platform Rules"}
        
        PlatformDispatch -->|"Instagram"| IG["Reels Hook + Emoji Bullets + 30 Tags"]
        PlatformDispatch -->|"YouTube"| YT["Shorts Title + Timestamps + SEO Tags"]
        PlatformDispatch -->|"X (Twitter)"| TW["280-Char Thread + Question Hook"]
        PlatformDispatch -->|"LinkedIn"| LI["Executive Article & Insights Summary"]
        PlatformDispatch -->|"Carousel"| CR["Slide-by-Slide Carousel Cards"]
    end
    
    IG --> PlatformOut[("Platform-Specific Output")]
    YT --> PlatformOut
    TW --> PlatformOut
    LI --> PlatformOut
    CR --> PlatformOut
```

---

## 7. Preview, Export and Deployment Module Diagram
> **Flowchart:** Platform-Specific Outputs → Preview → User Review → Export/Download → Cloud-Hosted Application

```mermaid
flowchart TD
    OutputsIn[("Platform-Specific Outputs")] --> PreviewScreen["Preview Interface (Results View)"]
    
    subgraph Review_Interface ["User Review & Interaction"]
        PreviewScreen --> VideoReview["Video Clip Review Player"]
        PreviewScreen --> TextReview["Caption & Tag Clipboard Review"]
        PreviewScreen --> QuizReview["Interactive Study Quiz & Extras Review"]
        
        VideoReview & TextReview & QuizReview --> UserDecision{"User Review"}
        UserDecision -->|"Adjust Parameters"| Reconfig["Reconfigure & Reprocess"]
        UserDecision -->|"Approve"| DownloadActions["Export / Download Options"]
    end
    
    subgraph Packaging_Stage ["Packaging & Distribution"]
        DownloadActions --> DirectDL["Download Individual Video Clip (MP4)"]
        DownloadActions --> ZipDL["Export Complete Pack (.zip Bundle)"]
    end
    
    subgraph Cloud_Deployment_Host ["Cloud-Hosted Application"]
        ZipDL -.-> CloudHost["Cloud-Hosted Application"]
        
        subgraph Infrastructure ["Containerized Cloud Architecture"]
            CloudHost --> Proxy["HTTPS Ingress / Reverse Proxy (Caddy / Nginx)"]
            Proxy --> FrontendApp["React 18 / Vite Frontend Container (Port 80/3000)"]
            Proxy --> BackendApp["FastAPI + Python 3.11 Backend Container (Port 8000)"]
            BackendApp --> FFmpegBinary["System FFmpeg Engine (Audio/Video Processing)"]
            BackendApp --> CloudGemini["Gemini AI Cloud API"]
            BackendApp --> StorageVol[("Persistent Docker Storage Volumes")]
        end
    end
```
