import java.util.Properties
import org.jetbrains.kotlin.gradle.dsl.JvmTarget

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

// The signing key: keystore.properties beside this project (local builds) or KP_KEYSTORE_* variables (GitHub
// Actions). One key for every build, so a new APK installs over the old one and keeps the app's data.
val signing = Properties().apply {
    val file = rootProject.file("keystore.properties")
    if (file.isFile) file.inputStream().use { load(it) }
    System.getenv("KP_KEYSTORE_FILE")?.let { setProperty("storeFile", it) }
    System.getenv("KP_KEYSTORE_PASSWORD")?.let { setProperty("storePassword", it) }
    System.getenv("KP_KEY_ALIAS")?.let { setProperty("keyAlias", it) }
    System.getenv("KP_KEY_PASSWORD")?.let { setProperty("keyPassword", it) }
}
val hasSigning = signing.getProperty("storeFile")?.let { file(it).isFile } == true

android {
    namespace = "io.github.k1tsune12.kitsunepixel"
    compileSdk = 35

    defaultConfig {
        applicationId = "io.github.k1tsune12.kitsunepixel"
        minSdk = 26
        targetSdk = 35
        versionCode = 3
        versionName = "1.5.1"
        ndk {
            abiFilters += listOf("arm64-v8a")
        }
    }

    signingConfigs {
        if (hasSigning) {
            create("kitsune") {
                storeFile = file(signing.getProperty("storeFile"))
                storePassword = signing.getProperty("storePassword")
                keyAlias = signing.getProperty("keyAlias")
                keyPassword = signing.getProperty("keyPassword")
            }
        }
    }

    buildTypes {
        debug {
            if (hasSigning) signingConfig = signingConfigs.getByName("kitsune")
        }
        release {
            isMinifyEnabled = false
            if (hasSigning) signingConfig = signingConfigs.getByName("kitsune")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    packaging {
        jniLibs.useLegacyPackaging = false
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(JvmTarget.JVM_17)
    }
}

// The Python core is the app's own app/ package, copied in at build time so the phone runs the same code as the PC.
val pythonOut = layout.buildDirectory.dir("kp-python")
val copyCore = tasks.register<Sync>("copyKitsuneCore") {
    from(rootProject.file("../app")) {
        exclude("**/__pycache__/**", "**/*.pyc")
        into("app")
    }
    into(pythonOut)
}
tasks.named("preBuild") { dependsOn(copyCore) }
tasks.matching { it.name.endsWith("PythonSources") }.configureEach { dependsOn(copyCore) }

chaquopy {
    defaultConfig {
        version = "3.13"
        pip {
            // every package pinned by hand: idotmatrix-api-client asks for a newer Pillow than Android has, and the
            // core runs on Pillow 11 (the test suite passes on it)
            options("--no-deps")
            install("pillow==11.0.0")
            install("chaquopy-libjpeg")
            install("chaquopy-freetype")
            install("cryptography==42.0.8")
            install("cffi==1.17.1")
            install("chaquopy-libffi")
            install("pycparser")
            install("segno==1.6.6")
            install("bleak==3.1.0")
            install("idotmatrix-api-client==2.0.0")
        }
        // the UI files and the models are read from disk, so the package is unpacked on the phone
        extractPackages("app")
    }
    sourceSets {
        getByName("main") {
            srcDir(pythonOut)
        }
    }
}
