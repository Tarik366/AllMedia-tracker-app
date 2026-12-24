plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

val syncMedyaSources by tasks.registering {
    description = "Syncs Medya Gunlugu backend/, static/, and public plugins/ into Android project."
    val repoRoot = rootProject.projectDir.parentFile
    val pyDest = file("src/main/python/backend")
    val staticDest = file("src/main/assets/bundle/static")
    val pluginsDest = file("src/main/assets/bundle/plugins")

    doLast {
        delete(pyDest, staticDest, pluginsDest)
        copy {
            from(File(repoRoot, "backend"))
            into(pyDest)
            exclude("**/__pycache__/**", "**/*.pyc", "**/*.pyo")
        }
        copy {
            from(File(repoRoot, "static"))
            into(staticDest)
        }
        copy {
            from(File(repoRoot, "plugins"))
            into(pluginsDest)
            exclude("**/__pycache__/**", "**/*.pyc")
        }
    }
}

tasks.named("preBuild") {
    dependsOn(syncMedyaSources)
}

android {
    namespace = "com.medyagunlugu.app"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.medyagunlugu.app"
        minSdk = 24
        targetSdk = 35
        versionCode = 250
        versionName = "2.5.0"

        ndk {
            // Chaquopy Python 3.12 supports 64-bit Android devices (arm64-v8a) and emulators (x86_64)
            abiFilters += listOf("arm64-v8a", "x86_64")
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
        }
        debug {
            applicationIdSuffix = ".debug"
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
}

chaquopy {
    defaultConfig {
        version = "3.12"
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("androidx.activity:activity-ktx:1.9.3")
    implementation("androidx.webkit:webkit:1.12.1")
    implementation("androidx.browser:browser:1.8.0")
}
