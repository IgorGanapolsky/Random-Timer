require "json"
require "open3"
require "tmpdir"
require "fileutils"
# Load on demand so other Fastlane lanes and tests do not require this dependency.
autoload :Xcodeproj, "xcodeproj"

module IOSAdHoc
  class Error < RuntimeError; end

  PROJECT = File.expand_path("../RandomTimer.xcodeproj", __dir__)
  HELPER = File.expand_path("../../scripts/ios_firebase_adhoc.py", __dir__)
  SIGNED_TYPES = %w[
    com.apple.product-type.application
    com.apple.product-type.application.watchapp
    com.apple.product-type.application.watchapp2
    com.apple.product-type.application.on-demand-install-capable
    com.apple.product-type.app-extension
    com.apple.product-type.extensionkit-extension
    com.apple.product-type.watchkit-extension
    com.apple.product-type.watchkit2-extension
  ].freeze
  UNSIGNED_TYPES = %w[
    com.apple.product-type.bundle.unit-test
    com.apple.product-type.bundle.ui-testing
    com.apple.product-type.framework
    com.apple.product-type.library.static
    com.apple.product-type.library.dynamic
    com.apple.product-type.bundle
  ].freeze

  def self.setting(target, project, configuration, key)
    layers = []
    [
      [target, target.build_configurations.find { |c| c.name == configuration }],
      [project, project.build_configurations.find { |c| c.name == configuration }]
    ].each do |_, config|
      next unless config
      layers << config.build_settings
      layers << config.config if config.respond_to?(:config)
    end
    layers.compact!
    layers.each do |settings|
      value = settings[key]
      return value.to_s unless value.nil? || value.to_s.empty?
      conditional = settings.keys.select { |k| k.to_s.start_with?("#{key}[") }.map { |k| settings[k].to_s }.reject(&:empty?).uniq
      raise Error, "Unsupported conditional #{key} for target #{target.name}" if conditional.length > 1
      return conditional.first if conditional.length == 1
    end
    nil
  end

  def self.open_project
    Xcodeproj::Project.open(PROJECT)
  end

  def self.targets(project = open_project)
    result = []
    project.native_targets.each do |target|
      type = target.product_type.to_s
      next if UNSIGNED_TYPES.include?(type)
      raise Error, "Unsupported Xcode product type #{type} for target #{target.name}" unless SIGNED_TYPES.include?(type)

      bundle = setting(target, project, "Release", "PRODUCT_BUNDLE_IDENTIFIER").to_s
      5.times do
        break unless bundle.match?(/\$(\([A-Za-z0-9_]+\)|\{[A-Za-z0-9_]+\})/)
        previous = bundle.dup
        bundle = bundle.gsub(/\$(?:\(([A-Za-z0-9_]+)\)|\{([A-Za-z0-9_]+)\})/) do
          name = Regexp.last_match(1) || Regexp.last_match(2)
          setting(target, project, "Release", name).to_s
        end
        break if previous == bundle
      end
      unless bundle.match?(/\A[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+\z/)
        raise Error, "Could not resolve a bundle identifier for target #{target.name}"
      end
      result << { name: target.name, bundle: bundle }
    end
    main = result.find { |t| t[:bundle] == "com.igorganapolsky.randomtimer" }
    raise Error, "Main Random Timer target was not found" unless main
    bundles = result.map { |t| t[:bundle] }
    raise Error, "Multiple signed targets share a bundle identifier" unless bundles.uniq.length == bundles.length
    result
  end

  def self.profiles(targets)
    profiles = {}
    paths = {}
    targets.each do |target|
      bundle = target[:bundle]
      name = ENV["sigh_#{bundle}_adhoc_profile-name"].to_s
      path = ENV["sigh_#{bundle}_adhoc_profile-path"].to_s
      if name.empty? || path.empty?
        raise Error, "No Ad Hoc profile for #{bundle}. Run the iOS Ad Hoc Provisioning workflow first."
      end
      profiles[bundle] = name
      paths[bundle] = path
    end
    [profiles, paths]
  end

  def self.helper(*args, input: nil)
    command = [ENV.fetch("ADHOC_PYTHON", "python3"), HELPER, *args]
    options = input.nil? ? {} : { stdin_data: input }
    output, error, status = Open3.capture3(*command, **options)
    puts output unless output.empty?
    raise Error, (error.strip.empty? ? "Ad Hoc helper failed" : error.strip) unless status.success?
    output
  end

  def self.set_build_number(targets, build_number)
    project = open_project
    names = targets.map { |t| t[:name] }
    project.native_targets.each do |target|
      next unless names.include?(target.name)
      config = target.build_configurations.find { |c| c.name == "Release" }
      raise Error, "Release configuration missing for target #{target.name}" unless config
      config.build_settings["CURRENT_PROJECT_VERSION"] = build_number.to_s
      config.build_settings.keys.each do |key|
        if key.to_s.start_with?("CURRENT_PROJECT_VERSION[")
          config.build_settings[key] = build_number.to_s
        end
      end
    end
    project.save
  end

  def self.current_build_number(targets, project = open_project)
    targets.map do |entry|
      target = project.native_targets.find { |t| t.name == entry[:name] }
      setting(target, project, "Release", "CURRENT_PROJECT_VERSION").to_i
    end.max || 0
  end
end
